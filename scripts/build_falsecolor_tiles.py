# -*- coding: utf-8 -*-
"""
TRANSCEND WebGIS - camada de imagem em falsa cor (SWIR1 / NIR / Red) para apoiar a validação.

Fonte: NASA HLS L30 v002 (Google Earth Engine), mesma coleção e máscara Fmask do mapa de cultivo
(Monitoring Toolbox/landcover_pipeline/HLS_Seasonal_Extract_Export.js).
Composto: mediana de jan–abr (pico das culturas) das safras 2022, 2023 e 2024
(safra = 1 out ano → 1 out ano+1, como no mapa), ou seja jan–abr de 2023, 2024 e 2025.
Bandas: R = B6 (SWIR1), G = B5 (NIR), B = B4 (Red). Vegetação verde, solo exposto rosado/marrom, água azul-escura.

Gera Webgis/public/tiles/falsecolor/{z}/{x}/{y}.webp (zoom 5–12, só teselas que tocam a bacia).

Uso:  pip install earthengine-api geopandas pillow
      python build_falsecolor_tiles.py            (gera tudo)
      python build_falsecolor_tiles.py --amostra  (estima tamanho com uma amostra de teselas)
"""
import sys, os, io, math, random, time, shutil
import concurrent.futures as cf
import ee, geopandas as gpd
from shapely.geometry import box
from shapely.ops import unary_union
from PIL import Image

BASE = r'C:/Users/b61237cs/Documents/TRANSCEND'
BACIA = os.path.join(BASE, '1_First_Derivable/Titicaca-new/asset/Desaguadero_Mauri_Caplina_basin.shp')
SAIDA = os.path.join(BASE, '3_FieldWork/Webgis/public/tiles/falsecolor')
ZMIN, ZMAX = 5, 12
QUALIDADE = 72          # WebP com perdas (com transparência fora da bacia)
SAFRAS = (2022, 2023, 2024)

ee.Initialize(project='ee-christhianscunha')

bacia = unary_union(gpd.read_file(BACIA).to_crs(4326).geometry).buffer(0)
bacia_ee = ee.Geometry(bacia.simplify(0.001).__geo_interface__)


def mascara(img):
    qa = img.select('Fmask')
    ok = (qa.bitwiseAnd(1 << 1).eq(0)            # nuvem
          .And(qa.bitwiseAnd(1 << 2).eq(0))      # adjacente à nuvem
          .And(qa.bitwiseAnd(1 << 3).eq(0))      # sombra
          .And(qa.bitwiseAnd(1 << 4).eq(0)))     # neve/gelo
    return img.updateMask(ok)


col = (ee.ImageCollection('NASA/HLS/HLSL30/v002')
       .filterBounds(bacia_ee)
       .filterDate(f'{SAFRAS[0]}-10-01', f'{SAFRAS[-1] + 1}-10-01')
       .filter(ee.Filter.calendarRange(1, 4, 'month'))
       .map(mascara)
       .select(['B6', 'B5', 'B4']))
img = col.median().clip(bacia_ee)

# Contraste: percentis 2–98 de cada banda dentro da bacia (amostra a 1 km basta para isso)
pct = img.reduceRegion(ee.Reducer.percentile([2, 98]), bacia_ee, 1000, maxPixels=1e9,
                       bestEffort=True, tileScale=16).getInfo()
vmin = [pct[f'{b}_p2'] for b in ('B6', 'B5', 'B4')]
vmax = [pct[f'{b}_p98'] for b in ('B6', 'B5', 'B4')]
print('imagens', col.size().getInfo(), '| min', [round(v, 3) for v in vmin], '| max', [round(v, 3) for v in vmax])
mapa = img.getMapId({'bands': ['B6', 'B5', 'B4'], 'min': vmin, 'max': vmax, 'gamma': 1.1})
buscar = mapa['tile_fetcher'].fetch_tile


def lon2x(lon, z): return (lon + 180) / 360 * 2 ** z
def lat2y(lat, z):
    s = math.sin(math.radians(lat)); return (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * 2 ** z
def x2lon(x, z): return x / 2 ** z * 360 - 180
def y2lat(y, z): return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2 ** z))))


def teselas():
    W, S, E, N = bacia.bounds
    for z in range(ZMIN, ZMAX + 1):
        for x in range(int(lon2x(W, z)), int(lon2x(E, z)) + 1):
            for y in range(int(lat2y(N, z)), int(lat2y(S, z)) + 1):
                if bacia.intersects(box(x2lon(x, z), y2lat(y + 1, z), x2lon(x + 1, z), y2lat(y, z))):
                    yield z, x, y


def gerar(t, gravar=True):
    z, x, y = t
    for tentativa in range(5):
        try:
            png = buscar(x=x, y=y, z=z); break
        except Exception:
            time.sleep(2 * (tentativa + 1))
    else:
        return t, -1
    im = Image.open(io.BytesIO(png)).convert('RGBA')
    if im.getchannel('A').getbbox() is None:
        return t, 0                                  # tesela vazia (fora da bacia): não grava
    buf = io.BytesIO(); im.save(buf, 'WEBP', quality=QUALIDADE, method=6)
    if gravar:
        d = os.path.join(SAIDA, str(z), str(x)); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f'{y}.webp'), 'wb') as f: f.write(buf.getvalue())
    return t, buf.tell()


lista = list(teselas())
print('teselas que tocam a bacia:', len(lista), {z: sum(1 for t in lista if t[0] == z) for z in range(ZMIN, ZMAX + 1)})

if '--amostra' in sys.argv:
    random.seed(1)
    amostra = random.sample([t for t in lista if t[0] == ZMAX], 40)
    with cf.ThreadPoolExecutor(8) as ex:
        tam = [s for _, s in ex.map(lambda t: gerar(t, gravar=False), amostra)]
    cheias = [s for s in tam if s > 0]
    media = sum(cheias) / max(len(cheias), 1)
    frac = len(cheias) / len(amostra)
    est = media * frac * len(lista)
    print(f'amostra z{ZMAX}: {len(cheias)}/{len(amostra)} com dados, média {media/1024:.1f} KB → estimativa total ~{est/1e6:.0f} MB')
    sys.exit()

shutil.rmtree(SAIDA, ignore_errors=True)
t0 = time.time(); n = tot = falhas = 0
with cf.ThreadPoolExecutor(12) as ex:
    for i, (t, s) in enumerate(ex.map(gerar, lista), 1):
        if s > 0: n += 1; tot += s
        elif s < 0: falhas += 1; print('falhou', t)
        if i % 500 == 0: print(f'{i}/{len(lista)}  {tot/1e6:.0f} MB  {time.time()-t0:.0f}s')
print(f'pronto: {n} teselas, {tot/1e6:.1f} MB, {falhas} falhas, {time.time()-t0:.0f}s')

# -*- coding: utf-8 -*-
"""
TRANSCEND WebGIS - camadas de imagem em falsa cor (SWIR1 / NIR / Red), uma por mês, para apoiar a validação.

Fonte: NASA HLS v002 (Google Earth Engine), Landsat (L30) + Sentinel-2 (S30), já harmonizados,
com a mesma máscara Fmask do mapa de cultivo (Monitoring Toolbox/landcover_pipeline/HLS_Seasonal_Extract_Export.js).
Uma camada por mês (MESES): mediana das imagens sem nuvem daquele mês. Juntar L30 e S30 dá ~3x mais
observações e reduz falhas por nuvem; onde o mês não teve nenhuma observação limpa, a tesela fica transparente.
O contraste (percentis 2–98) é calculado uma vez sobre o período todo e aplicado igual a todos os meses,
para que as cores sejam comparáveis entre eles.
Bandas: R = SWIR1 (L30 B6 / S30 B11), G = NIR (L30 B5 / S30 B8A), B = Red (B4).
Vegetação verde, solo exposto rosado/marrom, água azul-escura.

Gera Webgis/public/tiles/falsecolor_<aaaa_mm>/{z}/{x}/{y}.webp (zoom 5–12, só teselas que tocam a bacia).

Uso:  pip install earthengine-api geopandas pillow
      python build_falsecolor_tiles.py                 (gera todos os meses)
      python build_falsecolor_tiles.py 2025_10         (só um mês)
      python build_falsecolor_tiles.py --amostra       (cobertura e tamanho estimado de cada mês)
"""
import sys, os, io, math, random, time, shutil
import concurrent.futures as cf
import ee, geopandas as gpd
from shapely.geometry import box
from shapely.ops import unary_union
from PIL import Image

BASE = r'C:/Users/b61237cs/Documents/TRANSCEND'
BACIA = os.path.join(BASE, '1_First_Derivable/Titicaca-new/asset/Desaguadero_Mauri_Caplina_basin.shp')
TILES = os.path.join(BASE, '3_FieldWork/Webgis/public/tiles')
ZMIN, ZMAX = 5, 12
QUALIDADE = 72          # WebP com perdas (com transparência fora da bacia)
# id da camada → (início incluído, fim excluído)
MESES = {
    '2025_09': ('2025-09-01', '2025-10-01'),
    '2025_10': ('2025-10-01', '2025-11-01'),
    '2025_11': ('2025-11-01', '2025-12-01'),
}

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


BANDAS = ['B6', 'B5', 'B4']   # nomes finais (os do L30): SWIR1, NIR, Red


def hls(inicio, fim):
    l30 = ee.ImageCollection('NASA/HLS/HLSL30/v002').select(['B6', 'B5', 'B4', 'Fmask'], BANDAS + ['Fmask'])
    s30 = ee.ImageCollection('NASA/HLS/HLSS30/v002').select(['B11', 'B8A', 'B4', 'Fmask'], BANDAS + ['Fmask'])
    return (l30.merge(s30).filterBounds(bacia_ee).filterDate(inicio, fim).map(mascara).select(BANDAS))


# Contraste comum: percentis 2–98 de cada banda na mediana do período todo (amostra a 1 km basta)
inicio, fim = min(v[0] for v in MESES.values()), max(v[1] for v in MESES.values())
pct = hls(inicio, fim).median().reduceRegion(ee.Reducer.percentile([2, 98]), bacia_ee, 1000, maxPixels=1e9,
                                             bestEffort=True, tileScale=16).getInfo()
vmin = [pct[f'{b}_p2'] for b in BANDAS]
vmax = [pct[f'{b}_p98'] for b in BANDAS]
print(f'contraste {inicio} a {fim} | min', [round(v, 3) for v in vmin], '| max', [round(v, 3) for v in vmax])


def mapa_mes(mes):
    col = hls(*MESES[mes])
    img = col.median().clip(bacia_ee)
    return col, img, img.getMapId({'bands': BANDAS, 'min': vmin, 'max': vmax, 'gamma': 1.1})['tile_fetcher'].fetch_tile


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


def gerar(t, buscar, saida=None):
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
    if saida:
        d = os.path.join(saida, str(z), str(x)); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f'{y}.webp'), 'wb') as f: f.write(buf.getvalue())
    return t, buf.tell()


lista = list(teselas())
print('teselas que tocam a bacia:', len(lista), {z: sum(1 for t in lista if t[0] == z) for z in range(ZMIN, ZMAX + 1)})

pedidos = [a for a in sys.argv[1:] if not a.startswith('--')]
for mes in (pedidos or MESES):
    col, img, buscar = mapa_mes(mes)
    print(f'== {mes}: imagens {col.size().getInfo()}')

    if '--amostra' in sys.argv:
        # cobertura: % da bacia com pelo menos uma observação limpa no mês (a 1 km)
        cob = img.select('B4').mask().gt(0).reduceRegion(ee.Reducer.mean(), bacia_ee, 1000, maxPixels=1e9,
                                                          bestEffort=True, tileScale=16).getInfo()
        print(f'cobertura sem nuvem: {100 * list(cob.values())[0]:.1f} % da bacia')
        random.seed(1)
        amostra = random.sample([t for t in lista if t[0] == ZMAX], 40)
        with cf.ThreadPoolExecutor(8) as ex:
            tam = [s for _, s in ex.map(lambda t: gerar(t, buscar), amostra)]
        cheias = [s for s in tam if s > 0]
        media = sum(cheias) / max(len(cheias), 1)
        est = media * len(cheias) / len(amostra) * len(lista)
        print(f'amostra z{ZMAX}: {len(cheias)}/{len(amostra)} com dados, média {media/1024:.1f} KB -> estimativa ~{est/1e6:.0f} MB')
        continue

    saida = os.path.join(TILES, f'falsecolor_{mes}')
    shutil.rmtree(saida, ignore_errors=True)
    t0 = time.time(); n = tot = falhas = 0
    with cf.ThreadPoolExecutor(12) as ex:
        for i, (t, s) in enumerate(ex.map(lambda t: gerar(t, buscar, saida), lista), 1):
            if s > 0: n += 1; tot += s
            elif s < 0: falhas += 1; print('falhou', t)
            if i % 500 == 0: print(f'{i}/{len(lista)}  {tot/1e6:.0f} MB  {time.time()-t0:.0f}s')
    print(f'{mes} pronto: {n} teselas, {tot/1e6:.1f} MB, {falhas} falhas, {time.time()-t0:.0f}s')

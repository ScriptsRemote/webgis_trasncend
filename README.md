# TRANSCEND · WebGIS

Visor web de las bases del trabajo de campo en la cuenca del lago Titicaca (Perú y Bolivia), con
**validación en campo** del mapa de cultivo (puntos y polígonos con un cuestionario corto: ¿es cultivo?, cultivos,
riego o cobertura).
Interfaz en **español** y **inglés** (botones ES / EN), tema claro u oscuro.
Web viewer of the fieldwork datasets for the Lake Titicaca basin (Peru and Bolivia), with field validation.

El proyecto es un **servidor Node.js (Express)** pensado para **Render**: sirve el sitio (`public/`) y la API
`/api/validacoes`, que guarda las validaciones en **Supabase (PostgreSQL + PostGIS)**.

## Seguridad

- **Ninguna clave en el código ni en el GitHub.** La clave secreta de Supabase solo existe en las variables de
  entorno de Render (o en `.env` local, que el `.gitignore` excluye). El navegador habla solo con el propio
  servidor, que funciona como proxy hacia el banco.
- **Sin datos personales (GDPR).** No se piden nombre ni correo: del usuario solo se guardan la institución que
  representa y un cargo general (lista fija). La tabla tiene RLS sin políticas y las claves públicas no tienen ningún
  permiso: nadie de fuera puede leer las contribuciones. Solo el equipo del proyecto las ve (panel de Supabase o
  QGIS). Cada usuario ve en el mapa solo lo que él mismo creó.
- **Límite de intentos:** 20 envíos por minuto y 300 por día por IP en el servidor, más un límite en el banco
  (también por IP, y 5000 por día en total). La IP se guarda solo como hash.
- **Validación doble:** el servidor acepta solo los campos conocidos, con tipo y tamaño correctos (máx. 200 kB por
  envío, puntos y polígonos dentro de la región); el banco vuelve a revisar todo con restricciones `check`.
- **CORS cerrado:** la API responde solo al propio sitio (otros orígenes reciben 403), salvo los dominios que se
  pongan en `ALLOWED_ORIGINS`.
- **Cabeceras de seguridad** (helmet): CSP estricta (solo scripts propios), HSTS, `X-Frame-Options: DENY`,
  `nosniff`. Los errores nunca devuelven detalles internos.
- **Consentimiento:** el usuario acepta el uso de sus respuestas al indicar su perfil; la fecha queda en
  `consent_at` de cada validación.

## Publicar en Render (una vez)

1. **Banco** — en Supabase: *SQL Editor › New query*, pegue todo `supabase/setup.sql` y pulse **Run**
   (se puede repetir sin perder validaciones). Si la tabla viene de la versión 1, el script convierte las respuestas
   antiguas al cuestionario nuevo y **elimina las columnas `user_name` y `user_email`** (nombres y correos).
2. **Clave secreta** — Supabase › *Project Settings › API Keys* › **Secret keys** › copie la clave `sb_secret_…`.
   No la pegue en ningún archivo del proyecto.
3. **Render** — <https://dashboard.render.com> › *New › Blueprint* › conecte el repositorio
   `ScriptsRemote/webgis_trasncend`. Render lee `render.yaml` y pide las variables:
   - `SUPABASE_URL` = la *Project URL* (Supabase › Project Settings › Data API)
   - `SUPABASE_SECRET_KEY` = la clave `sb_secret_…`
   - `ALLOWED_ORIGINS` = vacío (solo si otro sitio debe usar la API)
4. Render instala, arranca y verifica `/healthz`. Cada `git push` en `main` publica de nuevo.

En el plan gratuito, el servicio se duerme tras 15 min sin uso; la primera visita después tarda ~1 min.

## Ejecutar en la computadora

```
npm install
copy .env.example .env      (complete SUPABASE_URL y SUPABASE_SECRET_KEY)
npm run dev                 → http://localhost:3000
```

Sin `.env` el mapa funciona igual, pero la API responde «servidor no disponible» y las validaciones quedan
pendientes en el navegador. Abrir `public/index.html` con doble clic también funciona (modo local, sin envío).

## Capas / Layers

| Capa | Archivo | Fuente |
|---|---|---|
| Cuenca de estudio | `public/data/basin.js` | HydroBASINS (Titicaca – Desaguadero – Mauri – Caplina) |
| Municipios (Bolivia) y distritos (Perú) en la cuenca, ≥ 1 % del área | `public/data/municipalities.js` | Bolivia municipios 2024; Perú per_admin_boundaries (adm3) |
| Carreteras principales (troncal, primaria, secundaria) | `public/data/roads.js` | © OpenStreetMap, 2 nov. 2026 |
| Ciudades y pueblos | `public/data/places.js` | © OpenStreetMap |
| **Mapa de cultivo 2022–2024** (única capa agrícola) | `public/tiles/cropland/` | **Proyecto TRANSCEND (UoM)**: imágenes HLS + clasificación supervisada Random Forest (machine learning), 30 m. Compuesto de los mapas anuales 2022, 2023 y 2024: cultivo cuando es cultivo en al menos 2 de los 3 años. Es el mapa que se valida |
| Mapas de cultivo 2024, 2023 y 2022 (apagados al abrir) | `public/tiles/cropland_<año>/` | Mapas anuales TRANSCEND (UoM), para comparar con el compuesto |
| Imágenes falso color SWIR/NIR/Rojo de sep., oct. y nov. 2025, una capa por mes (apagadas al abrir) | `public/tiles/falsecolor_2025_<mes>/` (WebP) | HLS v002 L30 + S30 (NASA, Landsat y Sentinel-2 armonizados, vía Google Earth Engine), mediana de cada mes, Fmask, mismo contraste en los tres meses; R = SWIR1, G = NIR, B = Rojo. Debajo de los mapas de cultivo, como apoyo a la validación |

Las capas agrícolas del pre-survey (Living Lab/Perú, áreas clasificadas de Bolivia, TDPS) ya no se muestran, para
que quede claro qué mapa se está validando.

Cada capa vectorial se puede descargar en GeoJSON (`public/data/download/`) desde el panel de capas.

## Validación en campo / Field validation

Pestaña **Validar**: el usuario indica una vez su **perfil** (institución que representa y cargo general, sin nombre
ni correo) y acepta el uso de sus respuestas. Marca un **punto** (recomendado: centro de un área homogénea de al menos
~100 × 100 m) o dibuja un **polígono** (área homogénea de 1 a 25 ha; más de 500 ha no se acepta) y responde:

1. **¿Es tierra de cultivo?** (`is_cropland`: sí / no)
2. **Si sí:** cultivos principales (`crops`, uno o más, o «no sé»; `otro` + `crop_other`) y acceso a riego
   (`irrigation`: `si` / `no` = secano / `no_sabe`). Con riego: tipo (`irrigation_type`) y fuente del agua
   (`water_source`), uno o más.
3. **Si no:** cobertura del suelo (`land_cover`; `otro` + `land_cover_other`).

**En el campo (GPS):** el botón «Punto en mi ubicación (GPS)» (panel Validar y barra del mapa) usa la ubicación del
celular, muestra la precisión en tiempo real y abre el mismo cuestionario; el botón de mira en el mapa solo muestra
«Mi ubicación». Requiere https (el sitio en Render) o localhost, y el permiso de ubicación del navegador. Puntos fuera
de la región de la cuenca no se aceptan. La precisión (`gps_accuracy`, m) queda en el aparato y en el GeoJSON
descargado (`location_source`, `gps_accuracy_m`); **no se envía al banco** (sería necesaria una columna nueva).

Sin internet el registro queda «pendiente» y se envía solo cuando vuelve la conexión.

| Campo | Valores |
|---|---|
| `job_title` | `tecnico`, `investigador`, `funcionario`, `ong`, `productor`, `estudiante`, `otro` |
| `crops` | `papa`, `papa_amarga`, `quinua`, `canahua`, `cebada_grano`, `cebada_forrajera`, `avena_forrajera`, `alfalfa`, `pasto_cultivado`, `haba`, `arveja`, `oca`, `olluco`, `isano`, `tarwi`, `trigo`, `maiz`, `hortalizas`, `descanso`, `otro`, `no_sabe` |
| `irrigation_type` | `superficie` (gravedad: surcos, inundación), `aspersion`, `goteo`, `otro`, `no_sabe` |
| `water_source` | `rio`, `lago`, `manantial`, `pozo`, `represa`, `qocha` (cosecha de agua de lluvia), `otro`, `no_sabe` |
| `land_cover` | `veg_natural`, `pastizal`, `humedal` (bofedal), `suelo_roca`, `otro` |

`no_sabe` no se combina con otras opciones de la misma pregunta. Para cambiar las listas hay que cambiar, juntos:
`public/js/validacao.js`, `public/js/i18n.js` (`val.*`), `server/validar.js` y los `check` de `supabase/setup.sql`.

### Ver y exportar los datos (solo el responsable)

- Supabase › **Table Editor › validations** (exportar a CSV).
- **QGIS**: *Capa › Añadir capa › PostgreSQL*, con los datos de Supabase › **Connect › Session pooler**;
  la columna `geom` (EPSG:4326) se abre como capa.
- **GeoJSON** desde el SQL Editor:
  ```sql
  select json_build_object('type','FeatureCollection','features', json_agg(ST_AsGeoJSON(v.*)::json))
  from public.validations v;
  ```

## Estructura

```
Webgis/
├── server/
│   ├── index.js          arranca el servidor (Render / local)
│   ├── app.js            Express: sitio, API, CORS, límites, cabeceras de seguridad
│   ├── validar.js        revisión de cada validación antes del banco
│   └── supabase.js       acceso a Supabase con la clave secreta (variables de entorno)
├── public/               sitio (lo único que se sirve en la web)
│   ├── index.html
│   ├── css/style.css     estilo (patrón de la Plataforma AmbGEO, colores UoM)
│   ├── js/app.js         mapa, capas, búsqueda, consulta por clic
│   ├── js/validacao.js   validación en campo (registro, dibujo, envío a /api)
│   ├── js/localizacao.js ubicación del aparato (GPS): botón «Mi ubicación» y APP.gps para validacao.js
│   ├── js/i18n.js        textos ES / EN
│   ├── js/tema.js        tema claro / oscuro
│   ├── sw.js             uso sin internet: guarda el sitio y las teselas de mapa base ya vistas
│   ├── vendor/           Leaflet 1.9.4, Leaflet-Geoman 2.17
│   ├── data/             capas vectoriales + meta.js + download/*.geojson
│   ├── tiles/            teselas (z5–z12): cultivo 2022–2024 y cada año (PNG), falso color por mes (WebP)
│   └── assets/           logo
├── supabase/setup.sql    tabla, funciones y permisos del banco (PostGIS)
├── render.yaml           configuración de Render
├── .env.example          variables de entorno (copiar a .env; .env no va al GitHub)
└── scripts/build_webgis_data.py   regenera public/data y public/tiles a partir de 3_FieldWork
```

## Actualizar los datos

```
pip install geopandas pyogrio rasterio pillow
python scripts/build_webgis_data.py "C:/Users/b61237cs/Documents/TRANSCEND/3_FieldWork"
```

El script lee `Bolivia/data/Bolivia_data.gpkg`, `Peru/data/Peru_data.gpkg`, `shared/shared_data.gpkg`
y `shared/Cropland_{2022,2023,2024}_basin.tif` (copiados de `1_First_Derivable/Titicaca-new/result/<año>/`; con ellos
crea el compuesto `shared/Cropland_2022_2024_basin.tif`), recorta a la cuenca, simplifica (≈ 10 m) y escribe `public/data/` y `public/tiles/`.

Las imágenes en falso color se generan aparte, con Google Earth Engine (cuenta autenticada; ~8 min y ~17 MB por mes).
Los meses están en `MESES` del script; para agregar o quitar un mes, cambie también la lista en `public/js/app.js`
y los nombres en `public/js/i18n.js`. Si se regenera un mes ya publicado, suba `VERSAO_TILES` en `public/sw.js`
(y cambie el nombre de la carpeta o agregue un `?v=` en `app.js`: el navegador guarda `tiles/` por 7 días):

```
pip install earthengine-api geopandas pillow
python scripts/build_falsecolor_tiles.py --amostra   (cobertura sin nubes y tamaño estimado de cada mes)
python scripts/build_falsecolor_tiles.py             (todos los meses; o un mes: ... 2025_10)
```

## Uso sin internet

`public/sw.js` (service worker) guarda en el aparato las teselas de mapa base (Esri, OSM) que ya se abrieron, hasta
~15 000 (las más antiguas se borran). Sin señal se muestran desde ahí y, si falta una de zoom cercano, se dibuja la de
un zoom menor ampliada. No hay descarga de zonas en bloque, porque las condiciones de uso de Esri y OSM no lo permiten:
antes de salir al campo, recorra con internet las zonas que va a visitar. El sitio (HTML/JS/datos) también abre sin
señal. Con cada cambio en `public/`, suba `VERSAO_SITE` en `sw.js` (y el `?v=` de `index.html`).

Notas: las geometrías están simplificadas para la web; para análisis use los GeoPackages originales.
Las carreteras y localidades (OSM) vienen de `shared/osm_basin.gpkg`, descargado para toda la cuenca el 2 nov. 2026.

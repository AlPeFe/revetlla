<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.png">
    <img src="assets/logo.png" alt="revetlla — foguera de revetlla amb senyera" width="420">
  </picture>
</p>

<p align="center">
  <em>La agenda de Cataluña y Andorra, encendida de una vez.</em><br>
  Eventos, fiestas, ferias y mercadillos por fechas — con la fuente y el enlace de cada evento.
</p>

<p align="center">
  <img alt="tests" src="https://img.shields.io/badge/tests-24%20passing-E4322B">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-221039">
  <img alt="deps" src="https://img.shields.io/badge/dependencies-0-FF8A1F">
  <img alt="license" src="https://img.shields.io/badge/license-MITNC--1.0-FFC93C">
</p>

---

**revetlla** (la verbena catalana de fuego y calderas) hace con la agenda lo que
una revetlla hace con el pueblo: **enciende las seis fuentes públicas a la vez**,
las mezcla en un único modelo de datos y te sirve la fiesta ordenada por días,
filtrando por fechas, lugar y texto. Sólo Cataluña y Andorra.

```bash
revetlla search --from hoy --days 3           # este fin de semana
revetlla search --days 7 --where girona       # cerca de Girona
revetlla search --from 2026-11-01 --to 2026-11-07 --free
revetlla search --from 2026-10-26 --to 2026-11-02 --region andorra
```

```
## Fuentes
| Fuente | Estado | Eventos | URL consultada |
| femturisme.cat | OK | 33 | https://femturisme.cat/es/agenda |
| festacatalunya.cat | OK | 813 | https://www.festacatalunya.cat/es |
| catalunya.com | OK | 21 | https://www.catalunya.com/es/que-hacer/agenda |
| agenda.cultura.gencat.cat | OK | 189 | https://agenda.cultura.gencat.cat/ |
| catalunyaturisme.cat | OK | 0 | https://catalunyaturisme.cat/es/agenda/ |
| mercadillosemanal.com | OK | 148 | https://www.mercadillosemanal.com/ |

### sábado 31/10/2026
- **[Castaween en Fondarella](https://femturisme.cat/es/agenda/castaween-en-fondarella)** — 📍 Fondarella · 🗓️ 31 oct 2026
  - 🔗 Fuente: **femturisme.cat** — https://femturisme.cat/es/agenda
```

## Vídeos de presentación

Dos piezas, dos técnicas, el mismo producto. Se generan desde código con **datos
reales** del CLI (nada inventado).

### 1. Demo de terminal (referencia funcional)

<p align="center">
  <a href="assets/demo.mp4">
    <img src="assets/demo.gif" alt="revetlla en acción: fuentes, búsqueda por fechas, tabla por lugar y Andorra" width="860">
  </a>
</p>

<p align="center">
  <sub>32 s · <a href="assets/demo.mp4">MP4 (H.264, 0,7 MB)</a> · <a href="assets/demo.gif">GIF</a></sub>
</p>

`scripts/make_demo.py` ejecuta los comandos, captura su stdout y lo anima sobre un
terminal dibujado con Pillow (tecleo, cursor, tablas alineadas); ffmpeg monta el vídeo.

### 2. Pieza ASCII — «Nit de revetlla» (marca)

<p align="center">
  <a href="assets/ascii-promo.mp4">
    <img src="assets/ascii-promo.gif" alt="Revetlla en ASCII: la noche, la foguera, las seis fuentes encendiéndose y la agenda real" width="760">
  </a>
</p>

<p align="center">
  <sub>31 s · 1280×720 · <a href="assets/ascii-promo.mp4">MP4 (4,8 MB)</a> · <a href="assets/ascii-promo.gif">GIF</a></sub>
</p>

`scripts/make_ascii_demo.py` aplica el pipeline del skill **ascii-video**:
cinco escenas (la noche y una chispa → la foguera con troncos y brasas → las seis
fuentes encendiéndose con sus cifras reales → la agenda real escrita sobre brasa →
el nombre en fuego ASCII con la senyera), tonemap adaptativo por percentiles,
feedback vertical tipo calor y una cadena de shaders por escena (bloom, chromatic,
scanlines, grain, vignette). El efecto de fuego, `vf_brasa`, es propio: envolvente
cónica con balanceo lateral, turbulencia de combustión en dos octavas, lenguas que
se desprenden y núcleo incandescente.

### Comparación

| | Demo de terminal | Pieza ASCII |
|---|---|---|
| Técnica | terminal simulado (Pillow) + salida real del CLI | canvas ASCII generativo + tonemap + shaders |
| Cuenta qué es y cómo se usa | **sí** (comandos, tabla, enlaces) | **sí**, en clave de marca (fuentes y eventos reales) |
| Legibilidad de datos | alta (texto nítido, monospace) | media (los datos son textura, no documentación) |
| Coste de producción | ~1 min de render, 0,7 MB | ~4 min de render, 4,8 MB |
| Uso | README, onboarding, docs | cabecera de repo, redes, presentación |
| Riesgo | cero dependencias extra | requiere `numpy` + `pillow` + `ffmpeg` solo para generar |

**Conclusión:** no compiten — el demo de terminal *documenta* y la pieza ASCII
*vende*. El README se queda con el demo arriba (funcional) y la pieza ASCII como
imagen de marca.

```bash
uv run --with pillow python scripts/make_demo.py                # assets/demo.*
uv run --with numpy --with pillow python scripts/make_ascii_demo.py  # assets/ascii-promo.*
uv run --with numpy --with pillow python scripts/make_ascii_demo.py --test-frames
```

## Instalar

**Cero dependencias** (sólo la stdlib de Python ≥ 3.9), así que instalar es trivial:

```bash
uv tool install /ruta/a/revetlla     # comando global aislado  (recomendado)
pipx install /ruta/a/revetlla        # equivalente con pipx
# desde el repo, sin instalar nada:
python3 -m revetlla search --days 3
```

Para refrescar el comando tras un `git pull`:

```bash
uv tool install --force /home/polaper/projects/revetlla
```

## Uso

```bash
revetlla search --from 2026-11-01 --to 2026-11-07
revetlla search --days 3 --where girona
revetlla search --days 14 --q jazz --free --limit 20
revetlla search --from 2026-10-26 --to 2026-11-02 --region andorra
revetlla search --days 7 --starting --source gencat,femturisme --format table
revetlla search --from hoy --days 3 --format json -o fin-de-semana.json
revetlla sources
```

### Opciones de `search`

| Opción | Descripción |
|---|---|
| `--from`, `--to` | Rango de fechas (`YYYY-MM-DD`, `DD/MM/YYYY`, `hoy`, `avui`, `mañana`) |
| `--days N` | N días desde `--from` (por defecto 7) |
| `--source, -s` | `all` (def.), o `femturisme`, `festacatalunya`, `catalunya-com`, `gencat`, `catalunyaturisme`, `mercadillos`. Repetible o separado por comas |
| `--region, -r` | `catalonia`, `andorra` o `all` (def.: ambos) |
| `--where, -w` | Filtro por municipio/comarca (insensible a acentos) |
| `--q` | Texto libre en título/descripción/categoría |
| `--free` | Sólo gratuitos (cuando el precio es conocido) |
| `--starting` | Sólo eventos que empiezan en el rango (excluye lo ya en curso) |
| `--limit, -n` | Máximo de eventos |
| `--format, -f` | `md` (def.), `table`, `json`, `csv` |
| `--no-url` | En `table`: oculta la columna URL (terminales estrechos) |
| `--out, -o` | Guarda la salida en fichero |
| `--no-details` | No enriquece con fichas de detalle (más rápido) |
| `--no-cache` / `--cache-ttl S` | Control de caché |
| `--no-dedupe` | No fusiona el mismo evento entre fuentes |
| `--verbose, -v` | Diagnóstico por fuente en stderr |

## Salida

`--format md` incluye siempre la tabla de fuentes y, por evento, el enlace y la fuente:

```
### sábado 01/11/2026
- **[Fira de Tardor](https://…)** — 📍 Cervera · 🗓️ 01 nov 2026 → 02 nov 2026 · 💶 Gratis
  - 🔗 Fuente: **catalunya.com** — https://www.catalunya.com/es/que-hacer/agenda
```

Estructura JSON:

```json
{
  "query": {"from": "2026-11-01", "to": "2026-11-07", "count": 42},
  "sources": {"gencat": {"name": "agenda.cultura.gencat.cat", "status": "ok", "count": 188, "url": "…"}},
  "events": [{"id": "…", "title": "…", "url": "…", "source": "gencat",
              "source_name": "agenda.cultura.gencat.cat", "start": "2026-11-03",
              "end": "2026-11-03", "city": "Girona", "region": "catalonia", "extra": {}}]
}
```

## Fuentes y método de extracción

| id | Sitio | Endpoint/método | Filtro fechas |
|---|---|---|---|
| `femturisme` | https://femturisme.cat/es/agenda | listado GET `?dataDesde=dd/mm/aaaa&dataFins=dd/mm/aaaa` + JSON-LD `schema.org/Event` de cada ficha | servidor + local |
| `festacatalunya` | https://www.festacatalunya.cat/es | `/api/events?page=N&per_page=100` (tarjetas HTML con fechas `dd/mm/aaaa`) | local (catálogo completo) |
| `catalunya-com` | https://www.catalunya.com/es/que-hacer/agenda | servlet AEM JSON con `modelFilter=Agenda&dataInici=…&dataFi=…` | servidor |
| `gencat` | https://agenda.cultura.gencat.cat/ | `/services/agenda/resultsList.json?c=<base64 de {dataOption:entreDates,dataDesde,dataFinsa}>` | servidor |
| `catalunyaturisme` | https://catalunyaturisme.cat/es/agenda/ | WP REST de The Events Calendar `/wp-json/tribe/events/v1/events?start_date=&end_date=` | servidor |
| `mercadillos` | https://www.mercadillosemanal.com/ | páginas `/en.<provincia>.el.<dia>`; JSON embebido (RSC) con `dias`/`horario` | generación de ocurrencias por día de la semana |

Ámbito: municipios de Cataluña + parroquias de Andorra. `revetlla/filters.py`
mantiene las listas y una denylist de provincias/ciudades de fuera de ámbito.

## Uso como librería

```python
from datetime import date
from revetlla.sources import resolve
from revetlla.filters import apply_filters
from revetlla.render import render_markdown

results = [s.fetch(date(2026, 11, 1), date(2026, 11, 7), cache_ttl=1800)
           for s in resolve(["all"])]
events = [e for r in results for e in r.events]
week = apply_filters(events, date(2026, 11, 1), date(2026, 11, 7), where="Girona")
print(render_markdown(week, dfrom=date(2026, 11, 1), dto=date(2026, 11, 7)))
```

## Skill para agentes

`SKILL.md` en la raíz es un *skill* en formato Agent Skills (frontmatter + reglas
de atribución), listo para Hermes, Claude Code/Desktop, Codex o cualquier harness
que lea `SKILL.md`: le enseña el comando, las fuentes y las trampas conocidas.

## Branding

| Fichero | Uso |
|---|---|
| `assets/icon.svg` / `icon.png` | avatar / social preview (512×512) |
| `assets/logo.svg` / `logo.png` | lockup para fons clar |
| `assets/logo-dark.svg` / `logo-dark.png` | lockup para fons fosc |
| `assets/wordmark.svg` / `wordmark.png` | nombre suelto |
| `assets/palette.md` | paleta y criterios de marca |

## Estructura

```
revetlla/
├── SKILL.md                 # skill para harnesss de IA (Agent Skills)
├── assets/                  # branding: icon, logo, logo-dark, wordmark, palette
├── revetlla/
│   ├── cli.py               # argumentos y orquestación
│   ├── filters.py           # fechas, ámbito geográfico, texto
│   ├── http.py              # urllib + reintentos + caché en disco
│   ├── models.py            # Event, limpieza HTML, dedupe, saneado de fechas
│   ├── render.py            # md / tabla / json / csv
│   └── sources/             # un adaptador por fuente
└── tests/                   # unittest, sin red (fixtures reales recortadas)
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Legal y cortesía

Los datos son de terceros y se obtienen de páginas públicas; el proyecto no
redistribuye bases de datos, sólo consulta y cita la fuente con enlace. Respeta
los términos de cada sitio, usa la caché y no lances barridos masivos. Cada
evento incluye `source_url` y `url` para la atribución.

## Licencia

MITNC-1.0 — ver [LICENSE](LICENSE).

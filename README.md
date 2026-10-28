# Eventero — agenda unificada de Cataluña y Andorra

Busca eventos, fiestas, ferias y mercadillos en **Cataluña y Andorra** desde la
terminal, la librería de Python o cualquier *harness* de IA (Hermes, Claude Code,
Codex, Cursor…), **con la fuente citada y el enlace a cada evento**.

- **6 fuentes** consultadas en paralelo y normalizadas a un modelo común.
- **Filtros por fechas** (`--from`, `--to`, `--days`), por lugar (`--where`),
  por texto (`--q`), gratuitos (`--free`) y por ámbito (`--region`).
- **Sólo Cataluña y Andorra**: los eventos de fuera de ámbito se descartan.
- **Cero dependencias** (sólo stdlib de Python ≥ 3.9) → funciona en cualquier sitio.
- Salidas **markdown / tabla / JSON / CSV**.
- Caché en disco para no castigar las webs de origen.

---

## Instalación

```bash
git clone git@github.com:AlPeFe/eventero.git
cd eventero
python3 -m eventero sources              # sin instalar nada

# o instalar el comando:
pipx install .        # recomendado
# pip install --user -e .
```

## Uso

```bash
eventero search --from 2026-11-01 --to 2026-11-07
eventero search --days 3 --where girona
eventero search --days 14 --q jazz --free --limit 20
eventero search --from 2026-10-26 --to 2026-11-02 --region andorra
eventero search --days 7 --starting --source gencat,femturisme --format table
eventero search --from hoy --days 3 --format json -o fin-de-semana.json
eventero sources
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
| `--out, -o` | Guarda la salida en fichero |
| `--no-details` | No enriquece con fichas de detalle (más rápido) |
| `--no-cache` / `--cache-ttl S` | Control de caché |
| `--no-dedupe` | No fusiona el mismo evento entre fuentes |
| `--verbose, -v` | Diagnóstico por fuente en stderr |

## Salida

`--format md` incluye siempre:

```
## Fuentes
| Fuente | Estado | Eventos | URL consultada |
...
### sábado 01/11/2026
- **[Fira de Tardor](https://…)** — 📍 Cervera · 🗓️ 01 nov 2026 → 02 nov 2026 · 💶 Gratis
  - 🔗 Fuente: **catalunya.com** — https://www.catalunya.com/es/que-hacer/agenda
```

La estructura JSON:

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

Ámbito: municipios de Cataluña + parroquias de Andorra. `eventero/filters.py`
mantiene las listas y una denylist de provincias/ciudades de fuera de ámbito.

## Uso como librería

```python
from datetime import date
from eventero.sources import resolve
from eventero.filters import apply_filters
from eventero.render import render_markdown

results = [s.fetch(date(2026, 11, 1), date(2026, 11, 7), cache_ttl=1800)
           for s in resolve(["all"])]
events = [e for r in results for e in r.events]
week = apply_filters(events, date(2026, 11, 1), date(2026, 11, 7), where="Girona")
print(render_markdown(week, dfrom=date(2026, 11, 1), dto=date(2026, 11, 7)))
```

## Estructura del proyecto

```
eventero/
├── SKILL.md                 # skill para harnesss de IA (Agent Skills)
├── eventero/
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

Los datos son de terceros y se obtienen de páginas públicas; este proyecto no
redistribuye bases de datos, sólo consulta y cita la fuente con enlace. Respeta
los términos de cada sitio, usa la caché y no lances barridos masivos.
Cada evento incluye su `source_url` y su `url` para atribución.

## Licencia

MIT — ver [LICENSE](LICENSE).

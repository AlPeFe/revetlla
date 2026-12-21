---
name: revetlla
description: Busca eventos, fiestas y ferias en Cataluña y Andorra por rango de fechas con fuente y enlace. Use when the user asks what to do / events / agenda / fiestas / ferias / mercadillos in Catalonia or Andorra on given dates.
license: LicenseRef-MITNC-1.0
metadata:
  version: 0.1.0
  language: python
  requirements: python>=3.9 (sin dependencias)
  author: Alex (AlPeFe)
---

# Revetlla — agenda de Cataluña y Andorra

Skill/CLI que consulta **seis fuentes públicas** de agenda, normaliza los eventos,
filtra por **fechas**, **lugar** y **texto**, y devuelve resultados **con la fuente
citada y el enlace a cada evento**. Sólo Cataluña y Andorra: el resto de España se
descarta explícitamente.

Fuentes soportadas:

| id | Sitio | Cómo se extrae |
|---|---|---|
| `femturisme` | femturisme.cat | listado con `dataDesde`/`dataFins` (dd/mm/aaaa) + JSON-LD de cada ficha |
| `festacatalunya` | festacatalunya.cat | endpoint JSON `/api/events?page=N&per_page=100` (catálogo completo, filtro local) |
| `catalunya-com` | catalunya.com | servlet JSON del buscador con `dataInici`/`dataFi` |
| `gencat` | agenda.cultura.gencat.cat | `/services/agenda/resultsList.json?c=<base64>` |
| `catalunyaturisme` | catalunyaturisme.cat | WP REST de The Events Calendar (`/wp-json/tribe/events/v1/events`) |
| `mercadillos` | mercadillosemanal.com | páginas por provincia y día de la semana (`/en.<prov>.el.<dia>`) |

## Cuándo usar este skill

- "¿Qué puedo hacer este fin de semana en Girona?"
- "Busca ferias gastronómicas en Cataluña del 1 al 15 de noviembre"
- "¿Hay mercadillos en Lleida el domingo?"
- "Eventos en Andorra esta semana"
- Cualquier petición de agenda cultural/festiva acotada a Cataluña o Andorra.

## Requisitos

Python 3.9 o superior. **Cero dependencias** (sólo stdlib), a propósito, para que
funcione en cualquier harness (Hermes, Claude Code/Desktop, Codex, Cursor, n8n…).

## Uso rápido

El comando se instala una vez y queda disponible en todo el sistema:

```bash
uv tool install .            # comando global aislado (recomendado)
pipx install .               # alternativa
revetlla search --days 3 --where girona
```

Sin instalar nada, desde el repo:

```bash
python3 -m revetlla search --from 2026-11-01 --to 2026-11-07
```

### Ejemplos canónicos

```bash
# 1) Fin de semana próximo, todas las fuentes, markdown con enlaces
revetlla search --from hoy --days 3

# 2) Rango explícito + filtro de lugar + sólo eventos gratuitos
revetlla search --from 2026-11-01 --to 2026-11-15 --where "baix empordà" --free

# 3) Un tipo de evento (búsqueda de texto en título/descripción)
revetlla search --days 14 --q "jazz" --limit 20

# 4) JSON para procesar en código
revetlla search --from 2026-11-01 --to 2026-11-07 --format json -o eventos.json

# 5) Sólo Andorra
revetlla search --from 2026-10-26 --to 2026-11-02 --region andorra

# 6) Sólo eventos que EMPIEZAN en el rango (excluye exposiciones ya en curso)
revetlla search --days 7 --starting --source gencat,femturisme

# 7) Fuentes disponibles
revetlla sources
```

## Reglas de respuesta (importantes)

Cuando uses este skill para contestar al usuario:

1. **Cita siempre la fuente** de cada evento: nombre del sitio + URL de la ficha.
   El formato markdown (`--format md`, por defecto) ya incluye `🔗 Fuente: …` en cada
   evento y una tabla `## Fuentes` con la URL consultada y el estado de cada sitio.
2. **Incluye el enlace** al evento (`url`), nunca sólo el título.
3. **No inventes** eventos, fechas ni precios: si una fuente falla, el informe la
   marca como `ERROR` y el resto sigue funcionando. Di al usuario qué fuente falló.
4. **No salgas de Cataluña ni Andorra.** Si el usuario pide otra zona, avísale de
   que este skill no la cubre.
5. **Avisa de los eventos `ongoing`** (exposiciones ya en curso, con `extra.ongoing`):
   están en el rango pero no empiezan en él.

## Salida

- `md` (por defecto): informe con cabecera (fechas, nº eventos), tabla de fuentes,
  agenda agrupada por día con lugar, fechas, precio, categoría, descripción corta,
  enlace y fuente. Ideal para responder al usuario tal cual.
- `table`: tabla compacta para terminal.
- `json`: `{query:{from,to,count}, sources:{…}, events:[{id,title,url,source,source_name,source_url,start,end,dates,city,region,category,price,description,retrieved_at,extra}]}`.
- `csv`: una fila por evento (para hojas de cálculo).

Campos clave por evento: `title`, `url`, `source`, `source_url`, `start`, `end`,
`city`, `region` (`catalonia` | `andorra`), `price`, `description`, `extra.also_in`
(otras fuentes donde aparece el mismo evento).

## Cómo usarlo desde código (API Python)

```python
from datetime import date
from revetlla.sources import resolve
from revetlla.filters import apply_filters

results = [src.fetch(date(2026, 11, 1), date(2026, 11, 7), cache_ttl=1800)
           for src in resolve(["all"])]
events = [e for r in results for e in r.events]
week = apply_filters(events, date(2026, 11, 1), date(2026, 11, 7), where="Girona")
for ev in sorted(week, key=lambda e: e.start):
    print(ev.start, ev.title, ev.url, ev.source_name)
```

## Notas y trampas conocidas

- **Cloudflare**: `catalunyaturisme.cat` y `mercadillosemanal.com` responden 403 a
  `curl` sin cabeceras de navegador; el módulo `revetlla/http.py` envía User-Agent
  real y `Accept-Language`. Si aun así bloquea, el informe lo marca como error.
- **festacatalunya** no tiene filtro de fechas en su API: se descarga el catálogo
  completo (≈1.900 eventos, ~3 s con 8 hilos) y se cachea 6 h.
- **mercadillosemanal** publica citas semanales, no fechas: se generan ocurrencias
  por cada día del rango que coincide con su día de la semana.
- **Fechas centinela** (`09/09/9999`) o rangos >3 años se normalizan a "sin fin" y se
  marcan `ongoing`.
- **Caché**: `~/.cache/revetlla/` (o `REVETLLA_CACHE_DIR`). TTL por fuente:
  femturisme 30 min, gencat/catalunya.com/catalunyaturisme 30 min, festacatalunya 6 h,
  mercadillos 7 días. `--no-cache` la ignora; `--cache-ttl 0` la desactiva.
- **Cortesía**: son webs públicas sin API oficial documentada (salvo Tribe y los
  JSON internos). Usa la caché, evita bucles agresivos y respeta sus términos.

## Solución de problemas

| Síntoma | Causa / arreglo |
|---|---|
| `ERROR: HTTP Error 403` en una fuente | Bloqueo anti-bot/CDN; reintenta más tarde o usa `--source` con las demás |
| `0 eventos` en un rango | Prueba `--days 30`, revisa `--region`, o comprueba `--source` concreto con `-v` |
| Salida enorme | `--limit 25`, `--starting`, o `--format table` |
| `Fuente desconocida` | `revetlla sources` lista los ids válidos |
| Todo tarda >30 s la primera vez | Normal: se llenan las cachés; las siguientes consultas bajan a 1-3 s |

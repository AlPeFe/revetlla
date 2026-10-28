"""Adaptador: catalunyaturisme.cat (WordPress + The Events Calendar).

El plugin expone la REST API de Tribe, que acepta rango de fechas y paginación:

    GET /wp-json/tribe/events/v1/events
        ?per_page=50&page=1&start_date=2026-11-01&end_date=2026-11-07

Nota: sin ``start_date``/``end_date`` el endpoint devuelve una ventana por
defecto que puede salir vacía; por eso siempre se pasan ambos extremos.
Requiere User-Agent de navegador (con curl "pelado" Cloudflare responde 403).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import List

from ..filters import parse_iso, region_for
from ..http import build_url, fetch_json
from ..models import Event, clean_html, sanitize_dates, truncate
from .base import Source

API = "https://catalunyaturisme.cat/wp-json/tribe/events/v1/events"
PUBLIC = "https://catalunyaturisme.cat/es/agenda/"


class CatalunyaTurismeSource(Source):
    id = "catalunyaturisme"
    name = "catalunyaturisme.cat"
    homepage = PUBLIC
    regions = ("catalonia",)

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        ttl = int(kwargs.get("cache_ttl", 1800) or 0)
        events: List[Event] = []
        page = 1
        while page <= 10:
            url = build_url(
                API,
                {
                    "per_page": 50,
                    "page": page,
                    "start_date": dfrom.isoformat(),
                    # el end_date es inclusivo a nivel de día: sumamos uno para no perder el último
                    "end_date": (dto + timedelta(days=1)).isoformat(),
                    "status": "publish",
                },
            )
            payload, _ = fetch_json(url, cache_ttl=ttl, tag="catalunyaturisme")
            if not isinstance(payload, dict):
                break
            batch = payload.get("events") or []
            for item in batch:
                ev = _to_event(item)
                if ev:
                    events.append(ev)
            total_pages = int(payload.get("total_pages") or 1)
            if page >= total_pages or not batch:
                break
            page += 1
        return events


def _to_event(item: dict):
    title = clean_html(item.get("title") or "").strip()
    if not title:
        return None
    start = parse_iso(item.get("start_date"))
    end = parse_iso(item.get("end_date")) or start
    if not start:
        return None
    start, end, ongoing = sanitize_dates(start, end)
    venue = item.get("venue") or {}
    city = (venue.get("city") or "").strip() or None
    place = (venue.get("venue") or "").strip() or None
    cost = (item.get("cost") or "").strip() or None
    cats = [clean_html(c.get("name", "")) for c in (item.get("categories") or []) if c.get("name")]
    excerpt = clean_html(item.get("excerpt") or item.get("description") or "")
    extra: dict = {}
    if place:
        extra["place"] = place
    if ongoing:
        extra["ongoing"] = True
    return Event(
        title=title,
        url=item.get("url") or PUBLIC,
        source="catalunyaturisme",
        source_name="catalunyaturisme.cat",
        source_url=PUBLIC,
        start=start,
        end=end,
        city=city,
        region=region_for(city, place),
        category=", ".join(cats[:2]) or None,
        price=cost,
        description=truncate(excerpt, 240) or None,
        extra=extra,
    )

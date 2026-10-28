"""Adaptador: festacatalunya.cat (ferias, fiestas y agenda cultural de Cataluña).

El sitio (Laravel + Livewire) expone un endpoint JSON interno que devuelve las
tarjetas ya renderizadas:

    GET https://www.festacatalunya.cat/api/events?page=1&per_page=100
    -> {"html": "...", "total": 1894, "perPage": 100, "lastPage": 19, ...}

No acepta filtro por fechas (se probó dataInici/dataFi/from/to/date_from/... y
siempre devuelve el total), así que se descarga el catálogo completo con caché
(6 h) y se filtra en local por solapamiento de fechas. Las páginas se piden en
paralelo para que la primera consulta tarde ~3 s en vez de ~40 s.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import List

from ..filters import region_for
from ..http import fetch_json
from ..models import Event, clean_html, sanitize_dates
from .base import Source

API = "https://www.festacatalunya.cat/api/events"
PER_PAGE = 100
CARD_SPLIT = re.compile(
    r'<a href="(?P<url>https://www\.festacatalunya\.cat/[^"]+)"[^>]*event-card"', re.S
)
TITLE_RE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
DATES_RE = re.compile(r">\s*(\d{2}/\d{2}/\d{4})\s*[-–]\s*(\d{2}/\d{2}/\d{4})\s*<")
CITY_RE = re.compile(r"<!-- Municipality -->\s*<p[^>]*>\s*(.*?)\s*</p>", re.S)


class FestaCatalunyaSource(Source):
    id = "festacatalunya"
    name = "festacatalunya.cat"
    homepage = "https://www.festacatalunya.cat/es"
    regions = ("catalonia",)
    supports_date_filter = False

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        ttl = int(kwargs.get("cache_ttl", 21600) or 0)
        first, _ = fetch_json(
            f"{API}?page=1&per_page={PER_PAGE}", cache_ttl=ttl, tag="festacatalunya"
        )
        if not isinstance(first, dict):
            return []
        pages = [first.get("html") or ""]
        last_page = int(first.get("lastPage") or 1)
        if last_page > 1:
            urls = [f"{API}?page={p}&per_page={PER_PAGE}" for p in range(2, last_page + 1)]

            def one(url: str) -> str:
                try:
                    payload, _ = fetch_json(url, cache_ttl=ttl, tag="festacatalunya")
                    return (payload or {}).get("html") or ""
                except Exception:  # noqa: BLE001 - una página caída no invalida el resto
                    return ""

            with ThreadPoolExecutor(max_workers=8) as pool:
                pages.extend(pool.map(one, urls))

        events: List[Event] = []
        for html in pages:
            events.extend(self._parse_cards(html))
        return [e for e in events if e.start is not None]

    def _parse_cards(self, html: str) -> List[Event]:
        matches = list(CARD_SPLIT.finditer(html))
        out: List[Event] = []
        for idx, m in enumerate(matches):
            end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(html)
            block = html[m.end(): end_pos]
            url = m.group("url")
            tm = TITLE_RE.search(block)
            if not tm:
                continue
            title = clean_html(tm.group(1))
            if not title:
                continue
            start = end = None
            dm = DATES_RE.search(block)
            if dm:
                start = _d(dm.group(1))
                end = _d(dm.group(2)) or start
            start, end, ongoing = sanitize_dates(start, end)
            cm = CITY_RE.search(block)
            city = clean_html(cm.group(1)) if cm else None
            out.append(
                Event(
                    title=title,
                    url=url,
                    source=self.id,
                    source_name=self.name,
                    source_url=self.homepage,
                    start=start,
                    end=end,
                    city=city,
                    region=region_for(city),
                    category=_category_from_url(url),
                    extra={"ongoing": ongoing} if ongoing else {},
                )
            )
        return out


def _d(text: str):
    try:
        return datetime.strptime(text, "%d/%m/%Y").date()
    except ValueError:
        return None


def _category_from_url(url: str) -> str:
    """Deducción de categoría a partir de la ruta (el listado trae el HTML del slug)."""
    path = url.split("festacatalunya.cat/", 1)[-1]
    root = path.split("/", 1)[0]
    return {
        "fires": "ferias y mercados",
        "festes": "fiestas",
        "musica-i-museus": "música y museos",
        "experiencies-i-rutes": "experiencias y rutas",
        "cultura-catalunya-museus-concerts-festivals-agenda-activitats": "cultura",
        "activitats-amb-nens-catalunya": "familia",
    }.get(root, "agenda")

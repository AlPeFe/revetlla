"""Adaptador: catalunya.com (Agència Catalana de Turisme).

El buscador de la Agenda es un servlet AEM que devuelve JSON y SÍ acepta rango
de fechas con ``dataInici`` / ``dataFi`` (ISO):

    GET /content/catalunyacom/es/es/cercadors/resultats-cerca/jcr:content/
        root/container/search_results_app_c.resultssearch.json
        ?modelFilter=Agenda&pageItems=100&searchPage=1&searchLocale=es
        &dataInici=2026-11-01&dataFi=2026-11-07
"""

from __future__ import annotations

from datetime import date
from typing import List

from ..filters import parse_iso, region_for
from ..http import build_url, fetch_json
from ..models import Event, sanitize_dates, truncate
from .base import Source

BASE = (
    "https://www.catalunya.com/content/catalunyacom/es/es/cercadors/resultats-cerca/"
    "jcr:content/root/container/search_results_app_c.resultssearch.json"
)
PUBLIC = "https://www.catalunya.com/es/que-hacer/agenda"


class CatalunyaComSource(Source):
    id = "catalunya-com"
    name = "catalunya.com"
    homepage = PUBLIC
    regions = ("catalonia",)

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        ttl = int(kwargs.get("cache_ttl", 1800) or 0)
        events: List[Event] = []
        page = 1
        page_size = 100
        while page <= 20:
            url = build_url(
                BASE,
                {
                    "textSearch": "",
                    "modelFilter": "Agenda",
                    "searchLocale": "es",
                    "pageItems": page_size,
                    "searchPage": page,
                    "dataInici": dfrom.isoformat(),
                    "dataFi": dto.isoformat(),
                },
            )
            payload, _ = fetch_json(url, cache_ttl=ttl, tag="catalunya-com")
            results = (payload or {}).get("results") or []
            for item in results:
                if str(item.get("type", "event")) != "event":
                    continue
                start = parse_iso(item.get("dateStart"))
                end = parse_iso(item.get("dateEnd")) or start
                start, end, ongoing = sanitize_dates(start, end)
                city = (item.get("location") or "").strip() or None
                title = (item.get("title") or "").strip()
                if not title or not start:
                    continue
                detail = item.get("detailUrl") or ""
                link = detail if detail.startswith("http") else f"https://www.catalunya.com{detail}"
                events.append(
                    Event(
                        title=title,
                        url=link,
                        source=self.id,
                        source_name=self.name,
                        source_url=PUBLIC,
                        start=start,
                        end=end,
                        city=city,
                        region=region_for(city),
                        category=item.get("category") or "Agenda",
                        description=truncate(item.get("imageAlt") or "", 200) or None,
                        extra={"ongoing": ongoing} if ongoing else {},
                    )
                )
            if len(results) < page_size:
                break
            page += 1
        return events

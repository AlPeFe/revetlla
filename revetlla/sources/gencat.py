"""Adaptador: agenda.cultura.gencat.cat (Agenda Cultural de la Generalitat).

La web es AEM + Mustache: el HTML no trae datos, los pide a un servicio JSON con
la consulta serializada en base64 en el parámetro ``c``:

    GET /services/agenda/resultsList.json
        ?offset=0&order=rellevancia&c=<base64({"keywords":"","dataOption":"entreDates",
                                              "dataDesde":"2026-11-01","dataFinsa":"2026-11-07"})>

Devuelve 9 resultados por página y ``totalResults``. Cada artículo trae
``denominacio`` (HTML), ``dataIniciFormatted``/``dataFiFormatted`` (dd/mm/aaaa),
``llocs``/``espais`` con municipio y comarca, ``gratuita`` y ``codi`` +
``urlFriendly`` para construir la URL pública:

    https://agenda.cultura.gencat.cat/ca/activitat.html/<codi>/<urlFriendly>
"""

from __future__ import annotations

import base64
import json
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from ..filters import region_for
from ..http import fetch_json
from ..models import Event, clean_html, sanitize_dates, truncate
from .base import Source

API = "https://agenda.cultura.gencat.cat/services/agenda/resultsList.json"
PUBLIC = "https://agenda.cultura.gencat.cat/"
DETAIL = "https://agenda.cultura.gencat.cat/ca/activitat.html/{codi}/{slug}"


class GencatSource(Source):
    id = "gencat"
    name = "agenda.cultura.gencat.cat"
    homepage = PUBLIC
    regions = ("catalonia",)

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        ttl = int(kwargs.get("cache_ttl", 1800) or 0)
        max_items = int(kwargs.get("max_items", 216) or 216)
        query = {
            "keywords": "",
            "dataOption": "entreDates",
            "dataDesde": dfrom.isoformat(),
            "dataFinsa": dto.isoformat(),
        }
        c = base64.b64encode(
            json.dumps(query, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")
        cq = urllib.parse.quote(c, safe="")

        def page_url(offset: int) -> str:
            return f"{API}?offset={offset}&order=rellevancia&c={cq}"

        events: List[Event] = []
        first, _ = fetch_json(page_url(0), cache_ttl=ttl, tag="gencat")
        if not isinstance(first, dict) or not first.get("success"):
            return events
        batches = [first.get("articles") or []]
        total = int(first.get("totalResults") or 0)
        per_page = len(batches[0]) or 9
        wanted = min(total or max_items, max_items)
        offsets = list(range(per_page, wanted, per_page))

        if offsets:
            def one(offset: int):
                try:
                    payload, _ = fetch_json(page_url(offset), cache_ttl=ttl, tag="gencat")
                    return (payload or {}).get("articles") or []
                except Exception:  # noqa: BLE001
                    return []

            with ThreadPoolExecutor(max_workers=8) as pool:
                batches.extend(pool.map(one, offsets))

        for arts in batches:
            for raw in arts:
                item = raw
                if isinstance(raw, str):
                    try:
                        item = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                ev = self._to_event(item)
                if ev:
                    events.append(ev)
        return events

    # ------------------------------------------------------------------ mapeo
    def _to_event(self, item: Dict[str, Any]) -> Optional[Event]:
        title = clean_html(item.get("denominacio") or "").strip('"“” ')
        if not title:
            return None
        start = _parse_dmy(item.get("dataIniciFormatted")) or _parse_jsdate(item.get("dataInici"))
        end = _parse_dmy(item.get("dataFiFormatted")) or _parse_jsdate(item.get("dataFi")) or start
        if not start:
            return None

        city, comarca = _place(item)
        start, end, ongoing = sanitize_dates(start, end)
        category = _first_tag(item.get("tagsAmbits")) or _first_tag(item.get("tagsCategories"))
        price = None
        if item.get("gratuita") in (True, "true", "Y", "y", 1):
            price = "Gratis"
        else:
            entrades = clean_html(item.get("entrades") or "")
            if entrades:
                price = truncate(entrades.split(" Els ")[0].split(" Preus")[0], 48)

        codi = str(item.get("codi") or "").strip()
        slug = (item.get("urlFriendly") or "").strip()
        url = DETAIL.format(codi=codi, slug=slug) if codi and slug else PUBLIC

        extra: Dict[str, Any] = {}
        if comarca:
            extra["comarca"] = comarca
        if ongoing:
            extra["ongoing"] = True

        return Event(
            title=title,
            url=url,
            source=self.id,
            source_name=self.name,
            source_url=PUBLIC,
            start=start,
            end=end,
            city=city,
            region=region_for(city, comarca),
            category=category,
            price=price,
            description=truncate(clean_html(item.get("descripcio") or item.get("subtitol") or ""), 240)
            or None,
            extra=extra,
        )


def _parse_dmy(value: Any) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_jsdate(value: Any) -> Optional[date]:
    """'Sat Nov 07 2026 00:00:00 GMT+0000' -> date."""
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%a %b %d %Y %H:%M:%S GMT%z", "%a %b %d %Y %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _place(item: Dict[str, Any]):
    """Saca municipio y comarca de ``llocs`` / ``espais`` / ``searchEspaiComarcamunicipi``."""
    for key in ("llocs", "espais", "espaisList"):
        block = item.get(key)
        rows: List[Dict[str, Any]] = []
        if isinstance(block, dict):
            rows = [block] if block.get("municipi") else [
                v for v in block.values() if isinstance(v, dict)
            ]
        elif isinstance(block, list):
            rows = [v for v in block if isinstance(v, dict)]
        for row in rows:
            city = (row.get("municipi") or row.get("localitat") or "").strip()
            comarca = (row.get("comarcaMunicipi") or row.get("comarca") or "").strip()
            if city:
                return city, comarca or None

    slugs = item.get("searchEspaiComarcamunicipi") or []
    if isinstance(slugs, list):
        for slug in slugs:
            parts = [p for p in str(slug).split("/") if p]
            if len(parts) >= 3:
                city = parts[-1].replace("-", " ")
                comarca = parts[-2].replace("-", " ")
                return city, comarca
    nom = clean_html(item.get("searchEspaiNom") or "").strip()
    if isinstance(nom, dict):
        nom = ""
    return (nom or None), None


def _first_tag(value: Any) -> Optional[str]:
    """'agenda:ambits/musica' | ['agenda:categories/concerts'] -> 'musica' / 'concerts'."""
    raw: Optional[str] = None
    if isinstance(value, list) and value:
        raw = str(value[0])
    elif isinstance(value, str) and value:
        raw = value
    if not raw:
        return None
    tag = raw.split("/")[-1].split(":")[-1]
    return clean_html(tag).strip() or None

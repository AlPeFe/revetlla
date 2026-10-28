"""Adaptador: femturisme.cat (agenda de Cataluña y Andorra, en 4 idiomas).

Cómo funciona (verificado a mano contra el sitio real):
  * El listado acepta filtros GET ``dataDesde`` / ``dataFins`` en formato dd/mm/aaaa:
    https://femturisme.cat/es/agenda?dataDesde=01/11/2026&dataFins=07/11/2026
  * Cada tarjeta es ``<a class="ft-card" href=".../es/agenda/slug" title="Título">``
    y la fecha aparece en ``<span class="ft-card__loc">`` como texto en castellano
    ("28 de octubre", "Del 25 al 30 de octubre").
  * La ficha del evento publica JSON-LD schema.org/Event con fecha exacta,
    municipio (addressLocality) y precio: se usa para enriquecer (con caché).
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from ..filters import region_for
from ..http import fetch
from ..models import Event, clean_html, sanitize_dates, truncate
from .base import Source

CARD_RE = re.compile(
    r'<a href="(?P<url>https://femturisme\.cat/es/agenda/[^"#]+)"[^>]*class="ft-card[^"]*"'
    r'[^>]*title="(?P<title>[^"]*)"[^>]*>',
    re.S,
)
LOC_RE = re.compile(r'<span class="ft-card__loc">(?P<loc>[^<]*)</span>', re.S)
TOTAL_RE = re.compile(r"<strong>(\d+)</strong>\s*resultados", re.S)
LDJSON_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)

MONTHS_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}


class FemtourismSource(Source):
    id = "femturisme"
    name = "femturisme.cat"
    homepage = "https://femturisme.cat/es/agenda"
    regions = ("catalonia", "andorra")

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        detail = bool(kwargs.get("details", True))
        max_detail = int(kwargs.get("max_detail", 80) or 80)
        ttl = int(kwargs.get("cache_ttl", 1800) or 0)

        cards: List[Tuple[str, str, str]] = []
        page = 1
        while page <= 12:
            url = (
                f"https://femturisme.cat/es/agenda?dataDesde={dfrom:%d/%m/%Y}"
                f"&dataFins={dto:%d/%m/%Y}"
            )
            if page > 1:
                url += f"&page={page}"
            html, _ = fetch(url, cache_ttl=ttl, tag="femturisme")
            found = list(CARD_RE.finditer(html))
            if not found:
                break
            for m in found:
                loc_m = LOC_RE.search(html, m.end())
                cards.append((m.group("url"), m.group("title"), loc_m.group("loc") if loc_m else ""))
            total_m = TOTAL_RE.search(html)
            total = int(total_m.group(1)) if total_m else None
            if total is not None and len(cards) >= total:
                break
            if len(found) < 20:  # última página
                break
            page += 1

        seen = set()
        uniq: List[Tuple[str, str, str]] = []
        for card in cards:
            if card[0] in seen:
                continue
            seen.add(card[0])
            uniq.append(card)

        if detail and uniq:
            with ThreadPoolExecutor(max_workers=8) as pool:
                enriched = list(
                    pool.map(lambda c: self._detail(c[0], ttl), uniq[:max_detail])
                )
        else:
            enriched = [None] * len(uniq)

        events: List[Event] = []
        for idx, (url, title, loc) in enumerate(uniq):
            info = enriched[idx] if idx < len(enriched) else None
            start, end = parse_spanish_range(loc, dfrom)
            city = None
            price = None
            description = None
            if info:
                start = info.get("start") or start
                end = info.get("end") or start
                city = info.get("city")
                price = info.get("price")
                description = info.get("description")
            start, end, ongoing = sanitize_dates(start, end)
            events.append(
                Event(
                    title=clean_html(title),
                    url=url,
                    source=self.id,
                    source_name=self.name,
                    source_url=self.homepage,
                    start=start,
                    end=end,
                    city=city or guess_city(title),
                    region=region_for(city),
                    category="agenda",
                    price=price,
                    description=truncate(description or "", 300) or None,
                    extra={"ongoing": ongoing} if ongoing else {},
                )
            )
        return [e for e in events if e.start is not None]

    # ------------------------------------------------------------------ ficha
    def _detail(self, url: str, ttl: int) -> Optional[Dict[str, object]]:
        try:
            html, _ = fetch(url, cache_ttl=max(ttl, 86400), tag="femturisme-detail")
        except Exception:  # noqa: BLE001 - el listado ya sirve; el detalle es extra
            return None
        for raw in LDJSON_RE.findall(html):
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict) or item.get("@type") != "Event":
                    continue
                start = _iso(item.get("startDate"))
                end = _iso(item.get("endDate")) or start
                loc = item.get("location") or {}
                city = None
                if isinstance(loc, dict):
                    city = loc.get("name")
                    addr = loc.get("address") or {}
                    if isinstance(addr, dict):
                        city = addr.get("addressLocality") or city
                price: Optional[str] = None
                offers = item.get("offers")
                if isinstance(offers, dict):
                    val = offers.get("price")
                    if val not in (None, "", "0", 0):
                        price = f"{val} €"
                elif item.get("isAccessibleForFree") is True:
                    price = "Gratis"
                return {
                    "start": start,
                    "end": end,
                    "city": city,
                    "price": price,
                    "description": clean_html(item.get("description") or ""),
                }
        return None


def _iso(value: object) -> Optional[date]:
    if not value:
        return None
    v = str(value)
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def parse_spanish_range(text: str, ref: date) -> Tuple[Optional[date], Optional[date]]:
    """Interpreta fechas en castellano del listado y resuelve el año.

    Ejemplos: "28 de octubre", "Del 25 al 30 de octubre",
    "Del 1 de septiembre al 31 de octubre", "Del 30 al 31 de octubre",
    "Del 15 de octubre al 1 de noviembre".
    """
    if not text:
        return None, None
    t = text.replace("…", "").replace("\u00a0", " ").strip().lower()
    t = re.sub(r"\s+y\s+", " ", t)

    # rango completo con meses en ambos extremos
    m = re.search(
        r"del?\s+(\d{1,2})\s+de\s+([a-záéíóú]+)\s+al?\s+(\d{1,2})\s+de\s+([a-záéíóú]+)", t
    )
    if m:
        d1, mo1, d2, mo2 = m.groups()
        if mo1 in MONTHS_ES and mo2 in MONTHS_ES:
            s = _mk(int(d1), MONTHS_ES[mo1], ref)
            e = _mk(int(d2), MONTHS_ES[mo2], ref, after=s)
            return s, e

    # rango dentro del mismo mes: "del 25 al 30 de octubre"
    m = re.search(r"del?\s+(\d{1,2})\s+al?\s+(\d{1,2})\s+de\s+([a-záéíóú]+)", t)
    if m:
        d1, d2, mo = m.groups()
        if mo in MONTHS_ES:
            s = _mk(int(d1), MONTHS_ES[mo], ref)
            e = _mk(int(d2), MONTHS_ES[mo], ref, after=s)
            return s, e

    # día único: "28 de octubre" / "30 de octubre"
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)", t)
    if m:
        d1, mo = m.groups()
        if mo in MONTHS_ES:
            s = _mk(int(d1), MONTHS_ES[mo], ref)
            return s, s
    return None, None


def _mk(day: int, month: int, ref: date, after: Optional[date] = None) -> Optional[date]:
    """Elige el año que deja la fecha más cerca de la referencia (y no anterior si ``after``)."""
    best: Optional[date] = None
    for year in (ref.year - 1, ref.year, ref.year + 1):
        try:
            cand = date(year, month, day)
        except ValueError:
            continue
        if after and cand < after:
            continue
        if best is None or abs((cand - ref).days) < abs((best - ref).days):
            best = cand
    return best


def guess_city(title: str) -> Optional[str]:
    """Extrae una pista de municipio del título ('... en Santa Susanna')."""
    m = re.search(r"\b(?:en|a|de|d')\s+([A-ZÁÉÍÓÚÑ][\w'’\-\. ]{2,40})$", title or "")
    if m:
        return m.group(1).strip()
    return None

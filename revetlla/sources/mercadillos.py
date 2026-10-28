"""Adaptador: mercadillosemanal.com (mercados semanales de Cataluña).

Los mercadillos no son eventos con fecha, sino citas semanales ("Martes y
sábados, de 9:00 a 13:30"). El sitio genera páginas por provincia y día:

    https://www.mercadillosemanal.com/en.barcelona.el.martes   (Barcelona, martes)
    https://www.mercadillosemanal.com/en.girona                (toda la provincia)

y cada página embebe un JSON (payload RSC de Next.js) con los campos
``clave / href / denominacion / lugar / dias / horario / puestos``.

Para un rango de fechas se consulta, por cada día de la semana implicado y cada
provincia catalana, la página de ese día, y se emite una ocurrencia por fecha.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Dict, List, Set

from ..http import fetch
from ..models import Event
from .base import Source

BASE = "https://www.mercadillosemanal.com"
PROVINCES = {
    "barcelona": "Barcelona",
    "girona": "Girona",
    "lleida": "Lleida",
    "tarragona": "Tarragona",
}
WEEKDAY_SLUG = {
    0: "el.lunes",
    1: "el.martes",
    2: "el.miercoles",
    3: "el.jueves",
    4: "el.viernes",
    5: "el.sabado",
    6: "el.domingo",
}
ENTRY_RE = re.compile(
    r'\{"clave":"(?P<clave>[^"]+)","href":"(?P<href>[^"]*)",'
    r'"denominacion":"(?P<denominacion>[^"]*)","lugar":"(?P<lugar>[^"]*)",'
    r'"dias":"(?P<dias>[^"]*)","horario":"(?P<horario>[^"]*)"'
)


class MercadillosSource(Source):
    id = "mercadillos"
    name = "mercadillosemanal.com"
    homepage = "https://www.mercadillosemanal.com/"
    regions = ("catalonia",)
    supports_date_filter = True

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        ttl = int(kwargs.get("cache_ttl", 604800) or 0)  # los horarios cambian poco
        dates = _dates_by_weekday(dfrom, dto)
        events: List[Event] = []
        cache: Dict[str, List[dict]] = {}

        for weekday, day_list in dates.items():
            slug = WEEKDAY_SLUG[weekday]
            for prov_slug, prov_name in PROVINCES.items():
                key = f"{prov_slug}|{slug}"
                if key not in cache:
                    url = f"{BASE}/en.{prov_slug}.{slug}"
                    try:
                        html, _ = fetch(url, cache_ttl=ttl, tag="mercadillos")
                        cache[key] = _parse_entries(html)
                    except Exception:  # noqa: BLE001 - una provincia caída no rompe el resto
                        cache[key] = []
                for entry in cache[key]:
                    for day in day_list:
                        events.append(
                            Event(
                                title=f"{entry['denominacion']}",
                                url=BASE + entry["href"] if entry["href"].startswith("/") else entry["href"],
                                source=self.id,
                                source_name=self.name,
                                source_url=f"{BASE}/en.{prov_slug}",
                                start=day,
                                end=day,
                                city=entry.get("lugar") or None,
                                region="catalonia",
                                category="mercado semanal",
                                price=None,
                                description=(
                                    f"Mercado semanal: {entry.get('dias', '')} · "
                                    f"{entry.get('horario', '')}".strip(" ·")
                                ),
                                extra={
                                    "puestos": entry.get("puestos"),
                                    "dias": entry.get("dias"),
                                    "horario": entry.get("horario"),
                                    "provincia": prov_name,
                                },
                            )
                        )
        return events


def _dates_by_weekday(dfrom: date, dto: date) -> Dict[int, List[date]]:
    out: Dict[int, List[date]] = {}
    day = dfrom
    while day <= dto:
        out.setdefault(day.weekday(), []).append(day)
        day += timedelta(days=1)
    return out


def _parse_entries(html: str) -> List[dict]:
    """Extrae los objetos JSON embebidos (el payload viene con comillas escapadas)."""
    text = html.replace('\\"', '"').replace("\\\\", "\\")
    entries: List[dict] = []
    seen: Set[str] = set()
    for m in ENTRY_RE.finditer(text):
        clave = m.group("clave")
        if clave in seen:
            continue
        seen.add(clave)
        entries.append(
            {
                "clave": clave,
                "href": m.group("href"),
                "denominacion": _unescape(m.group("denominacion")),
                "lugar": _unescape(m.group("lugar")),
                "dias": _unescape(m.group("dias")),
                "horario": _unescape(m.group("horario")).replace("\u00a0", " "),
            }
        )
    return entries


def _unescape(value: str) -> str:
    return (
        value.replace("\\u0026", "&")
        .replace("\\u00e0", "à")
        .replace("\\u00e9", "é")
        .replace("\\u00ed", "í")
        .replace("\\u00f3", "ó")
        .replace("\\u00fa", "ú")
        .replace("\\u00e7", "ç")
        .replace("\\u00b7", "·")
        .strip()
    )

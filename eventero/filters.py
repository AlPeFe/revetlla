"""Filtros: fechas, ámbito geográfico (Cataluña + Andorra) y texto."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Iterable, List, Optional, Sequence

from .models import Event, _norm, clean_html

# ------------------------------------------------------------------ fechas
FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d", "%d-%m-%Y")


def parse_date(value: Optional[str]) -> Optional[date]:
    """Acepta 'YYYY-MM-DD', 'DD/MM/YYYY', 'DD/MM/YY' o expresiones relativas."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    v = str(value).strip()
    if not v:
        return None
    today = date.today()
    rel = {
        "hoy": 0, "avui": 0, "today": 0,
        "manana": 1, "mañana": 1, "dema": 1, "tomorrow": 1,
    }
    key = _norm(v)
    if key in rel:
        return today + timedelta(days=rel[key])
    if key in ("finde", "fin de semana", "cap de setmana"):
        return next_weekend(today)
    for fmt in FORMATS:
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None


def parse_iso(value: Optional[str]) -> Optional[date]:
    """Parsea ISO-8601 completo ('2026-11-07 10:00:00', '...T...') o fecha simple."""
    if not value:
        return None
    v = str(value).strip()
    if not v:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(v[:19], fmt).date()
        except ValueError:
            continue
    if v[:7].count("-") == 2 and len(v) >= 10:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return parse_date(v)


def next_weekend(ref: date) -> date:
    """Sábado de la semana en curso (o del siguiente si ya es domingo)."""
    if ref.weekday() == 6:
        return ref + timedelta(days=6)
    return ref + timedelta(days=(5 - ref.weekday()) % 7)


def resolve_range(
    date_from: Optional[str], date_to: Optional[str], days: Optional[int] = None
) -> "tuple[date, date]":
    """Resuelve el rango de fechas del CLI. Sin argumentos: hoy → +7 días."""
    if date_from or date_to:
        start = parse_date(date_from) or date.today()
        end = parse_date(date_to) or start
    else:
        start = date.today()
        end = start + timedelta(days=(days or 7) - 1 if days else 6)
    if days and not date_to:
        end = start + timedelta(days=days - 1)
    if end < start:
        start, end = end, start
    return start, end


# ------------------------------------------------------------- ámbito geográfico
CATALONIA = "catalonia"
ANDORRA = "andorra"

ANDORRA_PARISHES = {
    "andorra la vella", "escaldes-engordany", "escaldes engordany", "encamp",
    "la massana", "massana", "ordino", "sant julia de loria", "canillo",
    "andorra", "principat d andorra", "pas de la casa", "arinsal", "pal",
    "sant julia", "grau roig", "soldeu", "el tarter", "canillo", "anyos",
    "llorts", "arans", "prats", "sispony", "l aldosa", "aixas", "aixovall",
    "bixessarri", "fontaneda", "la cortinada", "llorts", "segudet", "serrat",
}

# Provincias / regiones de España fuera de Cataluña: se descartan siempre.
OUT_OF_SCOPE = {
    "madrid", "valencia", "alicante", "castellon", "aragon", "zaragoza", "huesca",
    "teruel", "navarra", "pamplona", "la rioja", "logrono", "pais vasco",
    "guipuzcoa", "vizcaya", "alava", "asturias", "galicia", "a coruna", "lugo",
    "ourense", "pontevedra", "castilla", "segovia", "avila", "salamanca",
    "valladolid", "palencia", "burgos", "soria", "zamora", "leon", "lleo",
    "andalucia", "sevilla", "malaga", "granada", "cordoba", "jaen", "huelva",
    "cadiz", "almeria", "murcia", "cartagena", "extremadura", "badajoz",
    "caceres", "toledo", "cuenca", "guadalajara", "albacete", "ciudad real",
    "baleares", "illes balears", "mallorca", "menorca", "ibiza", "formentera",
    "palma", "palma de mallorca", "canarias", "tenerife", "gran canaria",
    "lanzarote", "fuerteventura", "ceuta", "melilla", "espana", "spain",
    # fuera de España que aparece en agendas catalanas
    "france", "francia", "paris", "orleans", "ceret", "perpignan", "perpinya",
    "toulouse", "montpellier", "occitanie", "carcassonne", "andorra la vella espana",
}


def detect_region(*texts: Optional[str]) -> Optional[str]:
    """Devuelve 'andorra', 'catalonia' o None (fuera de ámbito / desconocido)."""
    blob = _norm(" ".join(t for t in texts if t))
    if not blob:
        return None
    for parish in ANDORRA_PARISHES:
        if re.search(rf"(^|\b){re.escape(parish)}(\b|$)", blob):
            return ANDORRA
    for bad in OUT_OF_SCOPE:
        if re.search(rf"(^|\b){re.escape(bad)}(\b|$)", blob):
            return None
    return CATALONIA


OUT_OF_SCOPE_REGION = "out-of-scope"


def region_for(city: Optional[str], *hints: Optional[str]) -> str:
    """Región del evento a partir de su municipio.

    Sin municipio se asume Cataluña (todas las fuentes son agendas catalanas);
    con municipio fuera de Cataluña/Andorra se marca ``out-of-scope`` para que
    ``apply_filters`` lo descarte.
    """
    if city:
        return detect_region(city, *hints) or OUT_OF_SCOPE_REGION
    return CATALONIA


def in_scope(event: Event, scopes: Sequence[str]) -> bool:
    if not scopes:
        return True
    return event.region in scopes


def text_matches(event: Event, needle: str) -> bool:
    """Búsqueda libre insensible a acentos sobre título, ciudad, categoría y descripción."""
    if not needle:
        return True
    q = _norm(needle)
    haystack = _norm(
        " ".join(
            filter(
                None,
                [
                    event.title,
                    event.city or "",
                    event.category or "",
                    event.description or "",
                    event.extra.get("municipality", "") if event.extra else "",
                    event.extra.get("comarca", "") if event.extra else "",
                ],
            )
        )
    )
    return all(term in haystack for term in q.split())


def apply_filters(
    events: Iterable[Event],
    dfrom: date,
    dto: date,
    *,
    scopes: Sequence[str] = (CATALONIA, ANDORRA),
    where: Optional[str] = None,
    query: Optional[str] = None,
    free_only: bool = False,
) -> List[Event]:
    out: List[Event] = []
    for ev in events:
        if ev.start is None:
            continue
        if not ev.overlaps(dfrom, dto):
            continue
        if not in_scope(ev, scopes):
            continue
        if where and not text_matches(ev, where):
            continue
        if query and not text_matches(ev, query):
            continue
        if free_only:
            price = (ev.price or "").lower()
            if price and not any(k in price for k in ("grat", "free", "0€", "0 €", "0.00")):
                continue
        out.append(ev)
    return out


def split_scopes(value: Optional[str]) -> List[str]:
    if not value or value.strip().lower() in ("all", "todas", "tots"):
        return [CATALONIA, ANDORRA]
    items = []
    for raw in re.split(r"[,\s]+", value.strip().lower()):
        if raw in ("cataluna", "catalunya", "catalonia", "cataluña", "cat", "catalan"):
            items.append(CATALONIA)
        elif raw in ("andorra", "and"):
            items.append(ANDORRA)
    return items or [CATALONIA, ANDORRA]

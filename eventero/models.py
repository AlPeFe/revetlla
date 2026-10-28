"""Modelo de datos común para todos los adaptadores de fuentes."""

from __future__ import annotations

import hashlib
import html as _html
import re
from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any, Dict, List, Optional

_REGION_ANDORRA = "andorra"
_REGION_CATALONIA = "catalonia"


@dataclass
class Event:
    """Un evento normalizado, sea cual sea la fuente de la que venga."""

    title: str
    url: str
    source: str                      # id de la fuente, p.ej. "femturisme"
    source_name: str                 # nombre legible, p.ej. "femturisme.cat"
    source_url: str                  # URL de la página de la que se extrajo
    start: Optional[date] = None
    end: Optional[date] = None
    city: Optional[str] = None
    region: str = _REGION_CATALONIA  # "catalonia" | "andorra"
    category: Optional[str] = None
    price: Optional[str] = None
    description: Optional[str] = None
    retrieved_at: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------ utilidades
    @property
    def id(self) -> str:
        """Identificador estable (url canónica + fecha de inicio)."""
        raw = f"{self.source}|{self.url}|{self.start or ''}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]

    def overlaps(self, dfrom: date, dto: date) -> bool:
        """True si el evento tiene al menos un día dentro de [dfrom, dto]."""
        s = self.start or dfrom
        e = self.end or s
        return s <= dto and e >= dfrom

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["id"] = self.id
        d["start"] = self.start.isoformat() if self.start else None
        d["end"] = self.end.isoformat() if self.end else None
        d["dates"] = self.human_dates()
        return d

    def human_dates(self, lang: str = "es") -> str:
        if not self.start and not self.end:
            return ""
        s, e = self.start, self.end or self.start
        if s == e:
            return _fmt(s, lang)
        return f"{_fmt(s, lang)} → {_fmt(e, lang)}"

    def sort_key(self):
        return (self.start or date.max, (self.title or "").lower())


_MONTHS = {
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
    "ca": ["gen", "feb", "mar", "abr", "mai", "jun", "jul", "ago", "set", "oct", "nov", "des"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}


def _fmt(d: date, lang: str = "es") -> str:
    months = _MONTHS.get(lang, _MONTHS["es"])
    return f"{d.day:02d} {months[d.month - 1]} {d.year}"


# --------------------------------------------------------------------- limpieza
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_html(text: Optional[str]) -> str:
    """Quita etiquetas HTML y normaliza espacios (títulos/descripciones)."""
    if not text:
        return ""
    txt = _TAG_RE.sub(" ", str(text))
    # algunas fuentes escapan dos veces (&amp;uacute;), de ahí la doble pasada
    txt = _html.unescape(_html.unescape(txt))
    txt = txt.replace("\u00a0", " ").replace("\u200b", "")
    return _WS_RE.sub(" ", txt).strip()


def truncate(text: str, limit: int = 240) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:") + "…"


def sanitize_dates(start: Optional[date], end: Optional[date]) -> tuple:
    """Descarta fechas centinela ("09/09/9999") y rangos absurdos.

    Devuelve ``(start, end, ongoing)``: cuando el fin es una fecha centinela el
    evento se trata como indefinido (``end=None``) y se marca ``ongoing``.
    """
    sentinel_year = 9000
    ongoing = False
    if end is not None and end.year >= sentinel_year:
        end = None
        ongoing = True
    if start is not None and start.year >= sentinel_year:
        return None, None, ongoing
    if start and end and end < start:
        end = start
    if start and end and (end - start).days > 365 * 3:
        # rangos de más de 3 años: casi siempre "exposición permanente" mal fechada
        ongoing = True
    return start, end, ongoing


def merge_duplicates(events: List[Event], threshold: float = 0.83) -> List[Event]:
    """Une el mismo evento publicado en varias fuentes.

    Primero por clave exacta (título+fecha+ciudad) y después por similitud de
    título cuando coinciden fecha de inicio y ciudad (los títulos cambian de
    idioma entre fuentes: "Langostino" vs "Llagostí").
    """
    import difflib

    kept: List[Event] = []
    seen: Dict[str, Event] = {}
    buckets: Dict[tuple, List[Event]] = {}

    for ev in events:
        key = "|".join(
            [_norm(ev.title), (ev.start or date.min).isoformat(), _norm(ev.city or "")]
        )
        if key in seen:
            _add_alt(seen[key], ev)
            continue
        bkey = ((ev.start or date.min).isoformat(), _norm(ev.city or ""))
        duplicate = None
        for cand in buckets.get(bkey, []):
            ratio = difflib.SequenceMatcher(None, _norm(ev.title), _norm(cand.title)).ratio()
            if ratio >= threshold:
                duplicate = cand
                break
        if duplicate is not None:
            _add_alt(duplicate, ev)
            continue
        seen[key] = ev
        buckets.setdefault(bkey, []).append(ev)
        kept.append(ev)
    return kept


def _add_alt(kept: Event, other: Event) -> None:
    others = kept.extra.setdefault("also_in", [])
    ref = {"source": other.source, "url": other.url}
    if other.url != kept.url and ref not in others:
        others.append(ref)


def _norm(s: str) -> str:
    s = (s or "").lower()
    for a, b in (("à", "a"), ("á", "a"), ("è", "e"), ("é", "e"), ("í", "i"), ("ï", "i"),
                 ("ò", "o"), ("ó", "o"), ("ú", "u"), ("ü", "u"), ("ç", "c"), ("·l", "l")):
        s = s.replace(a, b)
    return _WS_RE.sub(" ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()

"""Registro de fuentes disponibles."""

from __future__ import annotations

from typing import Dict, Iterable, List

from .base import Source, SourceResult
from .catalunya_com import CatalunyaComSource
from .catalunyaturisme import CatalunyaTurismeSource
from .femturisme import FemtourismSource
from .festacatalunya import FestaCatalunyaSource
from .gencat import GencatSource
from .mercadillos import MercadillosSource

REGISTRY: Dict[str, Source] = {
    s.id: s
    for s in (
        FemtourismSource(),
        FestaCatalunyaSource(),
        CatalunyaComSource(),
        GencatSource(),
        CatalunyaTurismeSource(),
        MercadillosSource(),
    )
}

ALIASES = {
    "fem": "femturisme",
    "femturisme.cat": "femturisme",
    "festa": "festacatalunya",
    "festacatalunya.cat": "festacatalunya",
    "catalunya.com": "catalunya-com",
    "catalunyacom": "catalunya-com",
    "cultura": "gencat",
    "agenda.cultura.gencat.cat": "gencat",
    "gencat.cat": "gencat",
    "catalunyaturisme.cat": "catalunyaturisme",
    "mercadillosemanal": "mercadillos",
    "mercadillo": "mercadillos",
    "mercadillosemanal.com": "mercadillos",
}


def resolve(names: Iterable[str]) -> List[Source]:
    """Traduce ids/alias a objetos Source; 'all' devuelve todas."""
    selected: List[Source] = []
    for raw in names:
        key = (raw or "").strip().lower()
        if key in ("all", "todas", "tots", "*", ""):
            return list(REGISTRY.values())
        key = ALIASES.get(key, key)
        if key in REGISTRY:
            if REGISTRY[key] not in selected:
                selected.append(REGISTRY[key])
        else:
            raise KeyError(f"Fuente desconocida: {raw}")
    return selected or list(REGISTRY.values())


def describe() -> List[Dict[str, object]]:
    return [
        {
            "id": s.id,
            "name": s.name,
            "url": s.homepage,
            "regions": list(s.regions),
            "date_filter": s.supports_date_filter,
        }
        for s in REGISTRY.values()
    ]

"""Contrato común de los adaptadores de fuentes."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from ..models import Event


@dataclass
class SourceResult:
    """Eventos + estado de la consulta a una fuente (para poder atribuir y depurar)."""

    source: str
    name: str
    url: str
    events: List[Event] = field(default_factory=list)
    status: str = "ok"
    error: Optional[str] = None
    elapsed: float = 0.0
    cached: bool = False

    def report(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "url": self.url,
            "status": self.status,
            "error": self.error or "",
            "count": len(self.events),
            "elapsed_s": round(self.elapsed, 2),
            "cached": self.cached,
        }


class Source:
    """Clase base: cada fuente implementa ``fetch(dfrom, dto, **kwargs)``."""

    id = "base"
    name = "Base"
    homepage = ""
    regions = ("catalonia",)
    supports_date_filter = True

    def fetch(self, dfrom: date, dto: date, **kwargs: object) -> SourceResult:
        started = time.time()
        result = SourceResult(source=self.id, name=self.name, url=self.homepage)
        try:
            result.events = self._collect(dfrom, dto, **kwargs)
        except Exception as exc:  # noqa: BLE001 - una fuente rota no debe tumbar el resto
            result.status = "error"
            result.error = f"{type(exc).__name__}: {exc}"[:300]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for ev in result.events:
            if not ev.retrieved_at:
                ev.retrieved_at = stamp
        result.elapsed = time.time() - started
        return result

    def _collect(self, dfrom: date, dto: date, **kwargs: object) -> List[Event]:
        raise NotImplementedError

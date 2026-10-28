"""Salida en varios formatos: markdown (con fuentes y enlaces), tabla, JSON y CSV."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter, defaultdict
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

from .models import Event, truncate


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def render_markdown(
    events: Sequence[Event],
    *,
    dfrom: date,
    dto: date,
    sources_report: Optional[Dict[str, Dict[str, object]]] = None,
    title: Optional[str] = None,
    max_description: int = 220,
) -> str:
    """Informe legible con links a cada evento y atribución de fuente."""
    head = title or "Eventos en Cataluña y Andorra"
    lines = [f"# {head}", ""]
    lines.append(f"**Fechas:** {dfrom.isoformat()} → {dto.isoformat()}  ")
    lines.append(f"**Eventos:** {len(events)}  ")

    if sources_report:
        ok = [k for k, v in sources_report.items() if v.get("status") == "ok"]
        ko = [k for k, v in sources_report.items() if v.get("status") != "ok"]
        lines.append(f"**Fuentes consultadas:** {len(ok)} OK / {len(ko)} con error")
    lines.append("")

    if sources_report:
        lines.append("## Fuentes")
        lines.append("")
        rows = []
        for key, info in sources_report.items():
            status = "OK" if info.get("status") == "ok" else f"ERROR: {info.get('error', '')}"
            url = str(info.get("url", ""))
            rows.append([str(info.get("name", key)), status, str(info.get("count", 0)), f"[{url}]({url})"])
        widths = [max(len(r[i]) for r in rows + [["Fuente", "Estado", "Eventos"]]) for i in range(3)]
        lines.append(
            "| " + " | ".join(["Fuente".ljust(widths[0]), "Estado".ljust(widths[1]),
                                "Eventos".rjust(widths[2])]) + " | URL consultada |"
        )
        lines.append(
            "|" + "|".join(["-" * (w + 2) for w in widths]) + "|----------------|"
        )
        for name, status, count, url in rows:
            lines.append(
                f"| {name.ljust(widths[0])} | {status.ljust(widths[1])} | "
                f"{count.rjust(widths[2])} | {url} |"
            )
        lines.append("")

    if not events:
        lines.append("_No se han encontrado eventos para este filtro._")
        return "\n".join(lines) + "\n"

    by_day: Dict[str, List[Event]] = defaultdict(list)
    for ev in events:
        by_day[(ev.start or dfrom).isoformat()].append(ev)

    lines.append("## Agenda")
    lines.append("")
    for day in sorted(by_day):
        day_events = sorted(by_day[day], key=lambda e: (e.title or "").lower())
        try:
            d = date.fromisoformat(day)
            label = d.strftime("%A %d/%m/%Y")
            label_es = {
                "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado",
                "Sunday": "domingo",
            }
            for en, es in label_es.items():
                label = label.replace(en, es)
        except ValueError:
            label = day
        lines.append(f"### {label}")
        lines.append("")
        for ev in day_events:
            dates = ev.human_dates()
            place = ev.city or ev.extra.get("place") or "—"
            bits = [f"📍 {place}", f"🗓️ {dates}"]
            if ev.price:
                bits.append(f"💶 {ev.price}")
            if ev.category:
                bits.append(f"🏷️ {ev.category}")
            lines.append(f"- **[{_md_escape(ev.title)}]({ev.url})** — {' · '.join(bits)}")
            if ev.description:
                lines.append(f"  - {truncate(ev.description, max_description)}")
            src_line = f"  - 🔗 Fuente: **{ev.source_name}** — {ev.source_url}"
            also = ev.extra.get("also_in") or []
            if also:
                extra_refs = ", ".join(
                    f"[{a.get('source')}]({a.get('url')})" for a in also if a.get("url")
                )
                if extra_refs:
                    src_line += f" (también en {extra_refs})"
            lines.append(src_line)
        lines.append("")

    total_by_source = Counter(ev.source_name for ev in events)
    lines.append("## Resumen por fuente")
    lines.append("")
    for name, count in total_by_source.most_common():
        lines.append(f"- {name}: {count}")
    lines.append("")
    lines.append(
        "_Datos obtenidos en el momento de la consulta; verifica siempre horarios y "
        "precios en el enlace del evento._"
    )
    return "\n".join(lines) + "\n"


def render_table(events: Sequence[Event], show_url: bool = True) -> str:
    """Tabla de terminal; con ``show_url=False`` ocupa la mitad (terminales estrechos)."""
    if not events:
        return "Sin resultados.\n"
    header = ("FECHA", "EVENTO", "LUGAR", "FUENTE") + (("URL",) if show_url else ())
    rows: List[Tuple[str, ...]] = [header]
    for ev in events:
        row = (
            ev.human_dates(),
            truncate(ev.title, 70),
            truncate(ev.city or "—", 22),
            ev.source_name,
        )
        rows.append(row + ((ev.url,) if show_url else ()))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]) - 1)]
    out = []
    for idx, row in enumerate(rows):
        cells = []
        for i in range(len(widths)):
            cells.append(row[i].ljust(widths[i]))
        cells.append(row[-1])
        out.append("  ".join(cells).rstrip())
        if idx == 0:
            out.append("  ".join("-" * w for w in widths))
    return "\n".join(out) + "\n"


def render_json(
    events: Sequence[Event],
    *,
    dfrom: date,
    dto: date,
    sources_report: Optional[Dict[str, Dict[str, object]]] = None,
) -> str:
    payload = {
        "query": {
            "from": dfrom.isoformat(),
            "to": dto.isoformat(),
            "count": len(events),
        },
        "sources": sources_report or {},
        "events": [ev.to_dict() for ev in events],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def render_csv(events: Sequence[Event]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id", "fecha_inicio", "fecha_fin", "titulo", "lugar", "region",
            "categoria", "precio", "fuente", "url_fuente", "url_evento", "descripcion",
        ]
    )
    for ev in events:
        writer.writerow(
            [
                ev.id,
                ev.start.isoformat() if ev.start else "",
                (ev.end or ev.start).isoformat() if ev.start else "",
                ev.title,
                ev.city or "",
                ev.region,
                ev.category or "",
                ev.price or "",
                ev.source_name,
                ev.source_url,
                ev.url,
                truncate(ev.description or "", 300),
            ]
        )
    return buf.getvalue()


def render(
    fmt: str,
    events: Sequence[Event],
    *,
    dfrom: date,
    dto: date,
    sources_report: Optional[Dict[str, Dict[str, object]]] = None,
    title: Optional[str] = None,
    show_url: bool = True,
) -> str:
    fmt = (fmt or "md").lower()
    if fmt in ("md", "markdown"):
        return render_markdown(
            events, dfrom=dfrom, dto=dto, sources_report=sources_report, title=title
        )
    if fmt == "json":
        return render_json(events, dfrom=dfrom, dto=dto, sources_report=sources_report)
    if fmt == "csv":
        return render_csv(events)
    if fmt in ("table", "txt"):
        return render_table(events, show_url=show_url)
    raise ValueError(f"Formato no soportado: {fmt}")

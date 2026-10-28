"""CLI de Revetlla: busca eventos en Cataluña y Andorra desde varias fuentes.

Ejemplos:
    revetlla search --from 2026-11-01 --to 2026-11-07
    revetlla search --days 3 --where girona
    revetlla search --from hoy --days 10 --source gencat,femturisme --format json
    revetlla sources
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Dict, List, Sequence

from . import __version__
from .filters import CATALONIA, ANDORRA, apply_filters, resolve_range, split_scopes
from .models import Event, merge_duplicates
from .render import render
from . import sources as sources_mod

BANNER = r"""
   (  )   ) .      revetlla
    ) (  ( .       agenda de Catalunya i Andorra
   . ) ) . )       6 fonts · 1 foguera
"""


def _supports_color() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def print_banner() -> None:
    """Foguera de benvinguda (només en TTY i sense NO_COLOR)."""
    if not _supports_color():
        print("revetlla — agenda de Cataluña y Andorra")
        return
    flame = "\033[38;5;214m"
    ember = "\033[38;5;208m"
    seny = "\033[38;5;196m"
    dim = "\033[2m"
    reset = "\033[0m"
    print()
    print(f"{flame}      (  .  )      {ember}revetlla{reset}")
    print(f"{ember}    .  )  (  .     {dim}agenda de Catalunya i Andorra{reset}")
    print(f"{seny}   ▔▔▔▔▔▔▔▔▔▔▔    {dim}6 fonts · 1 foguera{reset}")
    print()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="revetlla",
        description=(
            "Revetlla — agenda unificada de eventos en Cataluña y Andorra. "
            "Fuentes: femturisme.cat, festacatalunya.cat, catalunya.com, "
            "agenda.cultura.gencat.cat, catalunyaturisme.cat, mercadillosemanal.com"
        ),
    )
    p.add_argument("--version", action="version", version=f"revetlla {__version__}")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("search", help="Busca eventos en un rango de fechas")
    s.add_argument("--from", dest="date_from", help="Fecha inicio (YYYY-MM-DD, DD/MM/YYYY, hoy, mañana)")
    s.add_argument("--to", dest="date_to", help="Fecha fin (inclusive)")
    s.add_argument("--days", type=int, default=None, help="Nº de días desde la fecha inicial (por defecto 7)")
    s.add_argument(
        "--source", "-s", action="append", default=None,
        help="Fuente(s): all, femturisme, festacatalunya, catalunya-com, gencat, "
             "catalunyaturisme, mercadillos (repetible o separado por comas)",
    )
    s.add_argument(
        "--region", "-r", default="catalonia,andorra",
        help="Ámbito: catalonia, andorra o 'all' (por defecto ambos)",
    )
    s.add_argument("--where", "-w", help="Filtra por lugar/municipio/comarca (texto)")
    s.add_argument("--q", "--query", dest="query", help="Filtra por texto en título/descripción")
    s.add_argument("--free", action="store_true", help="Sólo eventos gratuitos cuando el precio es conocido")
    s.add_argument("--limit", "-n", type=int, default=0, help="Máximo de eventos (0 = sin límite)")
    s.add_argument(
        "--starting", action="store_true",
        help="Sólo eventos que empiezan dentro del rango (excluye exposiciones ya en curso)",
    )
    s.add_argument(
        "--format", "-f", default="md",
        choices=["md", "markdown", "table", "json", "csv"],
        help="Formato de salida (md por defecto: incluye fuentes y enlaces)",
    )
    s.add_argument(
        "--no-url", action="store_true",
        help="En tabla: oculta la columna URL (terminales estrechos); los enlaces siguen en --format md/json",
    )
    s.add_argument("--out", "-o", help="Guarda la salida en un fichero")
    s.add_argument("--no-details", action="store_true", help="No enriquece con fichas de detalle (más rápido)")
    s.add_argument("--no-cache", action="store_true", help="Ignora la caché en disco")
    s.add_argument("--cache-ttl", type=int, default=1800, help="TTL de caché en segundos (0 = sin caché)")
    s.add_argument("--no-dedupe", action="store_true", help="No unir el mismo evento entre fuentes")
    s.add_argument("--timeout", type=int, default=45, help="Timeout por petición (s)")
    s.add_argument("--verbose", "-v", action="store_true", help="Traza de diagnóstico en stderr")

    sub.add_parser("sources", help="Lista las fuentes disponibles y su estado")
    sub.add_parser("version", help="Muestra la versión")
    return p


def _split_sources(values: Sequence[str] | None) -> List[str]:
    if not values:
        return ["all"]
    out: List[str] = []
    for v in values:
        out.extend([x.strip() for x in v.split(",") if x.strip()])
    return out or ["all"]


def cmd_search(args: argparse.Namespace) -> int:
    dfrom, dto = resolve_range(args.date_from, args.date_to, args.days)
    scopes = split_scopes(args.region)
    try:
        chosen = sources_mod.resolve(_split_sources(args.source))
    except KeyError as exc:
        print(f"[revetlla] {exc}", file=sys.stderr)
        return 2

    ttl = 0 if args.no_cache else args.cache_ttl
    opts = {
        "details": not args.no_details,
        "cache_ttl": ttl,
        "timeout": args.timeout,
    }

    def run(src):
        result = src.fetch(dfrom, dto, **opts)
        if args.verbose:
            print(
                f"[revetlla] {src.id}: {result.status} · {len(result.events)} eventos "
                f"· {result.elapsed:.2f}s",
                file=sys.stderr,
            )
            if result.error:
                print(f"[revetlla] {src.id}: {result.error}", file=sys.stderr)
        return result

    with ThreadPoolExecutor(max_workers=min(6, len(chosen))) as pool:
        results = list(pool.map(run, chosen))

    all_events: List[Event] = []
    report: Dict[str, Dict[str, object]] = {}
    for res in results:
        report[res.source] = res.report()
        all_events.extend(res.events)

    filtered = apply_filters(
        all_events,
        dfrom,
        dto,
        scopes=scopes,
        where=args.where,
        query=args.query,
        free_only=args.free,
    )
    filtered.sort(key=lambda e: e.sort_key())
    if args.starting:
        filtered = [e for e in filtered if e.start and dfrom <= e.start <= dto]
    if not args.no_dedupe:
        filtered = merge_duplicates(filtered)
    if args.limit and args.limit > 0:
        filtered = filtered[: args.limit]

    title = "Revetlla · Cataluña y Andorra" if len(scopes) == 2 else (
        "Agenda: Cataluña" if CATALONIA in scopes else "Agenda: Andorra"
    )
    if args.where:
        title += f" — {args.where}"
    if args.query:
        title += f" ('{args.query}')"

    output = render(
        args.format,
        filtered,
        dfrom=dfrom,
        dto=dto,
        sources_report=report,
        title=title,
        show_url=not args.no_url,
    )

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(output)
        print(f"[revetlla] {len(filtered)} eventos → {os.path.abspath(args.out)}", file=sys.stderr)
    else:
        sys.stdout.write(output)

    if not filtered:
        print(
            "[revetlla] sin resultados; prueba otro rango, --source o --where",
            file=sys.stderr,
        )
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    data = sources_mod.describe()
    rows = [("ID", "NOMBRE", "ÁMBITO", "FILTRO FECHAS", "URL")]
    for item in data:
        rows.append(
            (
                str(item["id"]),
                str(item["name"]),
                ",".join(item["regions"]),
                "sí" if item["date_filter"] else "no (filtro local)",
                str(item["url"]),
            )
        )
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    for idx, row in enumerate(rows):
        print("  ".join([row[i].ljust(widths[i]) for i in range(4)] + [row[4]]).rstrip())
        if idx == 0:
            print("  ".join("-" * w for w in widths))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in (None, "help"):
        print_banner()
        parser.print_help()
        return 0
    if args.command == "version":
        print(f"revetlla {__version__}")
        return 0
    if args.command == "sources":
        return cmd_sources(args)
    if args.command == "search":
        return cmd_search(args)
    parser.error(f"comando desconocido: {args.command}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

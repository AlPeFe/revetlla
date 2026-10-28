"""HTTP mínimo con urllib, reintentos, cabeceras de navegador y caché en disco.

Sin dependencias externas a propósito: el skill debe funcionar en cualquier
harness con un Python 3.9+ estándar.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Dict, Optional, Tuple

VERSION = "0.1.0"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
BASE_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "ca-ES,ca;q=0.9,es-ES;q=0.8,es;q=0.7,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "close",
    "Upgrade-Insecure-Requests": "1",
}


class FetchError(RuntimeError):
    """Error de red / HTTP al consultar una fuente."""


def cache_dir() -> str:
    base = os.environ.get("REVETLLA_CACHE_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "revetlla"
    )
    os.makedirs(base, exist_ok=True)
    return base


def _cache_path(url: str, tag: str) -> str:
    h = hashlib.sha1(f"{tag}|{url}".encode("utf-8")).hexdigest()[:20]
    return os.path.join(cache_dir(), f"{tag}-{h}.cache")


def fetch(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 45,
    retries: int = 3,
    cache_ttl: int = 0,
    tag: str = "http",
) -> Tuple[str, bool]:
    """Descarga ``url`` y devuelve ``(texto, from_cache)``.

    ``cache_ttl`` en segundos: 0 desactiva la caché, -1 cachea para siempre
    (útil para fixtures y pruebas offline).
    """
    if cache_ttl != 0:
        path = _cache_path(url, tag)
        if os.path.exists(path):
            age = time.time() - os.path.getmtime(path)
            if cache_ttl < 0 or age < cache_ttl:
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        return fh.read(), True
                except OSError:
                    pass

    hdrs = dict(BASE_HEADERS)
    if headers:
        hdrs.update(headers)

    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    raw = gzip.decompress(raw)
                elif enc == "deflate":
                    try:
                        raw = zlib.decompress(raw)
                    except zlib.error:
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                charset = resp.headers.get_content_charset() or "utf-8"
                text = raw.decode(charset, errors="replace")
            if cache_ttl != 0:
                try:
                    with open(_cache_path(url, tag), "w", encoding="utf-8") as fh:
                        fh.write(text)
                except OSError:
                    pass
            return text, False
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(0.6 * (2 ** attempt) + random.random() * 0.4)
            else:
                break
    raise FetchError(f"{url}: {last_err}")


def fetch_json(url: str, **kwargs: Any) -> Tuple[Any, bool]:
    text, cached = fetch(url, tag=kwargs.pop("tag", "json"), **kwargs)
    try:
        return json.loads(text), cached
    except json.JSONDecodeError as exc:  # pragma: no cover - defensive
        raise FetchError(f"{url}: respuesta no es JSON ({exc})") from exc


def build_url(base: str, params: Dict[str, Any]) -> str:
    """Añade query params descartando los valores vacíos."""
    clean = {k: v for k, v in params.items() if v not in (None, "")}
    if not clean:
        return base
    sep = "&" if urllib.parse.urlparse(base).query else "?"
    return base + sep + urllib.parse.urlencode(clean, doseq=True, safe="+:/,")

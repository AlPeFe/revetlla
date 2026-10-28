#!/usr/bin/env python3
"""Vídeo ASCII de presentación de revetlla — «Nit de revetlla».

Pipeline (skill ascii-video): INPUT → ANALYZE → SCENE_FN → TONEMAP → SHADE → ENCODE

    INPUT     datos reales de revetlla (se ejecuta el CLI y se cachea el JSON)
    ANALYZE   features sintéticas (pulso de llama, energía, chispas) — sin audio
    SCENE_FN  cinco escenas que devuelven un canvas uint8 (H,W,3)
    TONEMAP   normalización adaptativa por percentiles + gamma por escena
    SHADE     ShaderChain (bloom, chromatic, scanlines, grain, vignette…) + feedback
    ENCODE    tubería rawvideo → ffmpeg (H.264) y GIF con paleta

Requisitos (solo para generar el vídeo): ffmpeg + numpy + Pillow.
    uv run --with numpy --with pillow python scripts/make_ascii_demo.py --test-frames
    uv run --with numpy --with pillow python scripts/make_ascii_demo.py
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
DATA_CACHE = Path(__file__).resolve().parent / ".demo_data.json"

# ------------------------------------------------------------------ parámetros
VW, VH = 1280, 720
FPS = 30
DURATION = 31.0
CRF = 26  # el grano del shader encarece mucho el H.264: 26 deja ~5 MB en 31 s

# ------------------------------------------------------------------- paletas
# Rampa de densidad propia: del ascuas al núcleo incandescente.
PAL_BRASA = " .`',:;-~=+*xX%#@$&"
PAL_ESPURNA = " ·∙•◦●✦✧✳★✶"
PAL_CENDRA = " .`·,:;~-=+"
PAL_FAROL = " .·:;=+*#%@"
PAL_BLOCKS = " ░▒▓█"
PAL_BANNER = " ░▒▓█"

# Rampa de calor (brasa) — color discreto por nivel de valor.
COLORS_HEAT = [
    (26, 8, 18),
    (92, 16, 22),
    (168, 30, 20),
    (222, 60, 24),
    (249, 112, 26),
    (255, 158, 40),
    (255, 198, 58),
    (255, 224, 118),
    (255, 240, 176),
]
SENYERA_YELLOW = (255, 203, 5)
SENYERA_RED = (228, 50, 43)
NIT = (10, 8, 22)
VIOLETA = (26, 16, 44)


def find_font(bold: bool = False) -> str:
    name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    for base in (
        "/usr/share/fonts/truetype/dejavu/",
        "/usr/share/fonts/TTF/",
        "/usr/share/fonts/dejavu/",
        str(Path.home() / ".fonts"),
    ):
        p = Path(base) / name
        if p.exists():
            return str(p)
    out = subprocess.run(
        ["fc-match", "-f", "%{file}", "monospace:bold" if bold else "monospace"],
        capture_output=True, text=True,
    ).stdout.strip()
    if out and Path(out).exists():
        return out
    raise SystemExit("No encuentro DejaVu Sans Mono (instala fonts-dejavu).")


FONT_PATH = find_font(False)
FONT_BOLD = find_font(True)

# Caracteres que se pre-rasterizan
ALL_CHARS = set(
    PAL_BRASA + PAL_ESPURNA + PAL_CENDRA + PAL_FAROL + PAL_BLOCKS + PAL_BANNER
)
ALL_CHARS.update("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,-:;!?/|·")
ALL_CHARS.discard(" ")


# ------------------------------------------------------------------ utilidades
def log(msg: str) -> None:
    print(msg, flush=True)


def hsv2rgb(h, s, v):
    """HSV vectorizado -> (R,G,B) uint8."""
    h = np.asarray(h, dtype=np.float32) % 1.0
    s = np.asarray(s, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    c = v * s
    x = c * (1 - np.abs((h * 6) % 2 - 1))
    m = v - c
    r = np.zeros_like(h); g = np.zeros_like(h); b = np.zeros_like(h)
    mk = h < 1 / 6;            r[mk] = c[mk]; g[mk] = x[mk]
    mk = (h >= 1 / 6) & (h < 2 / 6); r[mk] = x[mk]; g[mk] = c[mk]
    mk = (h >= 2 / 6) & (h < 3 / 6); g[mk] = c[mk]; b[mk] = x[mk]
    mk = (h >= 3 / 6) & (h < 4 / 6); g[mk] = x[mk]; b[mk] = c[mk]
    mk = (h >= 4 / 6) & (h < 5 / 6); r[mk] = x[mk]; b[mk] = c[mk]
    mk = h >= 5 / 6;          r[mk] = c[mk]; b[mk] = x[mk]
    return (
        np.clip((r + m) * 255, 0, 255).astype(np.uint8),
        np.clip((g + m) * 255, 0, 255).astype(np.uint8),
        np.clip((b + m) * 255, 0, 255).astype(np.uint8),
    )


def mkc(R, G, B) -> np.ndarray:
    o = np.zeros(R.shape + (3,), dtype=np.uint8)
    o[..., 0] = R; o[..., 1] = G; o[..., 2] = B
    return o


def heat_color(val: np.ndarray, boost: float = 1.0, power: float = 1.0) -> np.ndarray:
    """Mapea un campo [0,1] a la rampa de brasa.

    ``power`` > 1 reserva el blanco para el núcleo: los valores medios quedan en
    naranja/rojo, que es lo que hace que el fuego se lea cálido.
    """
    pal = np.array(COLORS_HEAT, dtype=np.float32)
    idx = np.clip((np.asarray(val, dtype=np.float32) ** power) * (len(COLORS_HEAT) - 1) * boost,
                  0, len(COLORS_HEAT) - 1.001)
    lo = np.floor(idx).astype(int)
    hi = np.minimum(lo + 1, len(COLORS_HEAT) - 1)
    frac = (idx - lo)[..., None]
    out = pal[lo] * (1 - frac) + pal[hi] * frac
    return np.clip(out, 0, 255).astype(np.uint8)


def val2char(v: np.ndarray, mask: np.ndarray, pal: str) -> np.ndarray:
    n = len(pal)
    idx = np.clip((v * n).astype(int), 0, n - 1)
    out = np.full(v.shape, " ", dtype="U1")
    for i, ch in enumerate(pal):
        out[mask & (idx == i)] = ch
    return out


def blend_canvas(base: np.ndarray, top: np.ndarray, mode: str = "screen", opacity: float = 1.0) -> np.ndarray:
    a = base.astype(np.float32) / 255.0
    b = top.astype(np.float32) / 255.0
    if mode == "screen":
        r = 1 - (1 - a) * (1 - b)
    elif mode == "add":
        r = np.clip(a + b, 0, 1)
    elif mode == "difference":
        r = np.abs(a - b)
    elif mode == "exclusion":
        r = a + b - 2 * a * b
    elif mode == "lighten":
        r = np.maximum(a, b)
    elif mode == "multiply":
        r = a * b
    else:
        r = b
    if opacity < 1.0:
        r = a * (1 - opacity) + r * opacity
    return np.clip(r * 255, 0, 255).astype(np.uint8)


def tonemap(canvas: np.ndarray, gamma: float = 0.75, black: float = 2, white: float = 253) -> np.ndarray:
    f = canvas.astype(np.float32)
    sub = f[::4, ::4]
    lo, hi = np.percentile(sub, 1), np.percentile(sub, 99.5)
    if hi - lo < 10:
        hi = max(hi, lo + 10)
    f = np.clip((f - lo) / (hi - lo), 0, 1)
    np.power(f, gamma, out=f)
    np.multiply(f, white - black, out=f)
    np.add(f, black, out=f)
    return np.clip(f, 0, 255).astype(np.uint8)


# --------------------------------------------------------------- ruido / campos
def _hash2d(ix, iy):
    n = ix * 374761393 + iy * 668265263
    n = (n ^ (n >> 13)) * 1274126177
    return ((n ^ (n >> 16)) & 0x7FFFFFFF).astype(np.float32) / 0x7FFFFFFF


def _smootherstep(t):
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (t * 6 - 15) + 10)


def value_noise(x, y):
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    fx = _smootherstep(x - ix)
    fy = _smootherstep(y - iy)
    n00 = _hash2d(ix, iy); n10 = _hash2d(ix + 1, iy)
    n01 = _hash2d(ix, iy + 1); n11 = _hash2d(ix + 1, iy + 1)
    nx0 = n00 * (1 - fx) + n10 * fx
    nx1 = n01 * (1 - fx) + n11 * fx
    return nx0 * (1 - fy) + nx1 * fy


def vf_fbm(g, f, t, S, octaves=4, freq=0.07, gain=0.5, lacunarity=2.0, speed=0.2, bri=0.8):
    val = np.zeros((g.rows, g.cols), dtype=np.float32)
    amp, fx, fy = 1.0, freq, freq * 0.85
    for i in range(octaves):
        phase = t * speed * (1 + i * 0.3)
        x = g.cc * fx + phase + i * 17.3
        y = g.rr * fy - phase * 0.6 + i * 31.7
        val = val + value_noise(x, y) * amp
        amp *= gain; fx *= lacunarity; fy *= lacunarity
    max_amp = (1 - gain ** octaves) / (1 - gain)
    return np.clip(val / max_amp * bri * (0.65 + f.get("rms", 0.3) * 0.6), 0, 1)


def vf_brasa(g, f, t, S, speed=30.0, width=0.22, turb=1.0, height=0.98):
    """EFECTO PROPIO — campo de fuego vivo.

    Coordenadas normalizadas al marco (x e y en [-1,1] reales, sin distorsión de
    aspecto), de modo que el ancho del fuego es una fracción del ancho del vídeo.
    Anatomía: envolvente cónica con balanceo lateral, turbulencia de combustión
    en dos octavas que asciende, lenguas que se desprenden y núcleo incandescente.
    """
    xr = (g.cc / g.cols - 0.5) * 2.0                 # -1 … 1 (ancho)
    yr = (g.rows - 1 - g.rr) / max(g.rows - 1, 1)    # 0 base … 1 arriba
    h = np.clip(yr / height, 0, 1)

    # balanceo lateral de toda la llama
    sway = (value_noise(g.rr * 0.07, t * 0.55) - 0.5) * 0.42 * h
    xr2 = xr - sway

    # envolvente: ancha en la base, afilada arriba, con dedos orgánicos
    env_w = width * (1.0 - h ** 0.55) + 0.010
    fingers = 0.09 * np.sin(xr2 * 14.0 + t * 2.2) * h
    env = np.clip(1.0 - (np.abs(xr2 + fingers) / np.maximum(env_w, 1e-4)) ** 1.35, 0, 1)

    # combustión: ruido 2D que sube, dos octavas
    n1 = value_noise(g.cc * 0.09, (g.rr - t * speed) * 0.08)
    n2 = value_noise(g.cc * 0.22 + 11.3, (g.rr - t * speed * 1.8) * 0.18)
    comb = 0.6 * n1 + 0.4 * n2

    pulse = 0.9 + 0.16 * math.sin(t * 3.1) + f.get("rms", 0.3) * 0.18
    temp = (1.0 - h * 0.55) * (0.40 + 1.10 * comb) * pulse
    val = np.clip(env * temp * 1.9, 0, 1)

    # lenguas desprendidas por encima de la masa
    licks = np.clip((comb - 0.55) * 3.0, 0, 1) * env * np.clip(1 - h * 0.3, 0, 1)
    val = np.clip(val + licks * 0.55 * turb, 0, 1)

    # núcleo incandescente en la base
    core = np.clip(1 - np.abs(xr2) / (width * 0.75), 0, 1) ** 2 * np.clip(1 - h * 1.7, 0, 1)
    val = np.clip(val + core * 0.9, 0, 1)

    # desgarros: dos bolsas de vacío que rompen la simetría del cono
    gap = value_noise(g.cc * 0.05 + 3.7, g.rr * 0.06 - t * 0.4)
    val = np.clip(val * (0.55 + 0.75 * gap), 0, 1)
    return val


def log_mask(g, angle_deg=22.0, length=0.86, thickness=0.020, y_frac=0.935):
    """Troncos cruzados bajo la foguera: dos barras con pendiente opuesta."""
    px = (g.cc / g.cols - 0.5) * 2.0            # -1 … 1 ancho
    py = g.rr / g.rows - y_frac                 # 0 = fila de los troncos
    out = np.zeros((g.rows, g.cols), dtype=np.float32)
    slope = math.tan(math.radians(angle_deg)) * 0.42
    for sign in (+1, -1):
        line_y = px * slope * sign
        dist = np.abs(py - line_y)
        inside = np.abs(px) < length / 2
        bar = np.clip(1 - (dist - thickness) / 0.008, 0, 1) * inside
        out = np.maximum(out, bar)
    return out


def ember_bed(g, t, warmth=1.0):
    """Lecho de ascuas en la base + troncos oscuros con borde caliente."""
    yr = (g.rows - 1 - g.rr) / max(g.rows - 1, 1)
    xr = (g.cc / g.cols - 0.5) * 2.0
    band = np.exp(-((yr - 0.010) ** 2) / (2 * 0.018 ** 2))
    spread = np.clip(1 - (np.abs(xr) / 0.62) ** 1.5, 0, 1)
    flicker = 0.7 + 0.3 * value_noise(g.cc * 0.25, t * 2.2)
    val = np.clip(band * spread * flicker * warmth * 1.5, 0, 1)
    mask = val > 0.05
    chars = val2char(val, mask, PAL_BRASA)
    colors = heat_color(np.clip(val * 0.85, 0, 1), 0.98, power=1.75)
    logs = log_mask(g)
    lm = logs > 0.55
    chars[lm] = "\u2588"
    colors[lm] = np.array((66, 30, 20), dtype=np.uint8)
    rim = (logs > 0.15) & ~lm
    chars[rim] = "\u2593"
    colors[rim] = np.array((162, 72, 34), dtype=np.uint8)
    return chars, colors


def vf_ring(g, cx=0.5, cy=0.5, radius=0.2, thickness=0.012, aspect=1.0):
    """Anillo gaussiano en coordenadas de marco (círculo real, sin deformar)."""
    dx = (g.cc / g.cols - cx)
    dy = (g.rr / g.rows - cy) * aspect
    d = np.sqrt(dx ** 2 + dy ** 2)
    return np.exp(-((d - radius) ** 2) / (2 * thickness ** 2))


# --------------------------------------------------------------------- grid
class GridLayer:
    def __init__(self, font_path: str, font_size: int):
        self.font = ImageFont.truetype(font_path, font_size)
        asc, desc = self.font.getmetrics()
        self.cw = int(self.font.getbbox("M")[2] - self.font.getbbox("M")[0])
        self.ch = int(asc + desc)
        self.cols = VW // self.cw
        self.rows = VH // self.ch
        self.ox = (VW - self.cols * self.cw) // 2
        self.oy = (VH - self.rows * self.ch) // 2
        self.rr = np.arange(self.rows, dtype=np.float32)[:, None]
        self.cc = np.arange(self.cols, dtype=np.float32)[None, :]
        cx, cy = self.cols / 2.0, self.rows / 2.0
        asp = self.cw / self.ch
        self.dx = self.cc - cx
        self.dy = (self.rr - cy) * asp
        self.dist = np.sqrt(self.dx ** 2 + self.dy ** 2)
        self.angle = np.arctan2(self.dy, self.dx)
        self.dist_n = self.dist / (max(cx, cy) + 1e-6)
        self.bm: Dict[str, np.ndarray] = {}
        for c in ALL_CHARS:
            img = Image.new("L", (self.cw, self.ch), 0)
            ImageDraw.Draw(img).text((0, 0), c, fill=255, font=self.font)
            arr = np.array(img, dtype=np.float32) / 255.0
            if arr.max() > 0:
                self.bm[c] = arr

    def render(self, chars: np.ndarray, colors: np.ndarray, canvas: np.ndarray | None = None) -> np.ndarray:
        if canvas is None:
            canvas = np.zeros((VH, VW, 3), dtype=np.uint8)
        # solo celdas con carácter: recorrido espacial completo, coste bajo
        lit = np.argwhere(chars != " ")
        for r, c in lit:
            ch = chars[r, c]
            bm = self.bm.get(ch)
            if bm is None:
                continue
            y = self.oy + r * self.ch
            x = self.ox + c * self.cw
            if y + self.ch > VH or x + self.cw > VW:
                continue
            canvas[y:y + self.ch, x:x + self.cw] = np.maximum(
                canvas[y:y + self.ch, x:x + self.cw],
                (bm[:, :, None] * colors[r, c]).astype(np.uint8),
            )
        return canvas


def text_mask(g: GridLayer, text: str, size_px: int, bold: bool = True,
              y_center: float = 0.5, letter_spacing: int = 0) -> np.ndarray:
    """Texto -> máscara a resolución de grid (para esténcils de fuego)."""
    font = ImageFont.truetype(FONT_BOLD if bold else FONT_PATH, size_px)
    W, H = g.cols * g.cw, g.rows * g.ch
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    if letter_spacing:
        widths = [d.textlength(ch, font=font) for ch in text]
        total = sum(widths) + letter_spacing * (len(text) - 1)
        x = (W - total) / 2
        bbox = d.textbbox((0, 0), "M", font=font)
        y = H * y_center - (bbox[3] + bbox[1]) / 2
        for ch, w in zip(text, widths):
            d.text((x, y), ch, font=font, fill=255)
            x += w + letter_spacing
    else:
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((W - tw) / 2 - bbox[0], H * y_center - th / 2 - bbox[1]), text, font=font, fill=255)
    return np.array(img.resize((g.cols, g.rows), Image.BILINEAR), dtype=np.float32) / 255.0


def stamp_text(ch, co, text, row, col, color, spacing=0, mask=None):
    """Escribe texto celda a celda en un grid (con máscara de aparición opcional)."""
    x = col
    for i, char in enumerate(text):
        if 0 <= row < ch.shape[0] and 0 <= x < ch.shape[1]:
            if mask is None or mask[i]:
                ch[row, x] = char
                co[row, x] = color
        x += 1 + spacing


# ------------------------------------------------------------------ shaders
_vig_cache: Dict[tuple, np.ndarray] = {}


def sh_vignette(c, s=0.22):
    k = (c.shape[0], c.shape[1], round(s, 2))
    if k not in _vig_cache:
        Y = np.linspace(-1, 1, c.shape[0])[:, None]
        X = np.linspace(-1, 1, c.shape[1])[None, :]
        _vig_cache[k] = np.clip(1.0 - np.sqrt(X ** 2 + Y ** 2) * s, 0.12, 1).astype(np.float32)
    return np.clip(c * _vig_cache[k][:, :, None], 0, 255).astype(np.uint8)


def sh_bloom(c, thr=120, strength=0.55):
    sm = c[::4, ::4].astype(np.float32)
    br = np.where(sm > thr, sm, 0)
    for _ in range(3):
        p = np.pad(br, ((1, 1), (1, 1), (0, 0)), mode="edge")
        br = (p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:] +
              p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:] +
              p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]) / 9.0
    bl = np.repeat(np.repeat(br, 4, axis=0), 4, axis=1)[:c.shape[0], :c.shape[1]]
    return np.clip(c.astype(np.float32) + bl * strength, 0, 255).astype(np.uint8)


def sh_chromatic(c, amt=3):
    a = int(amt)
    if a < 1:
        return c
    o = c.copy()
    o[:, a:, 0] = c[:, :-a, 0]
    o[:, :-a, 2] = c[:, a:, 2]
    return o


def sh_scanlines(c, intensity=0.08, spacing=3):
    m = np.ones(c.shape[0], dtype=np.float32)
    m[::spacing] = 1.0 - intensity
    return np.clip(c * m[:, None, None], 0, 255).astype(np.uint8)


def sh_grain(c, amt=8):
    noise = np.random.randint(-amt, amt + 1, (c.shape[0] // 2, c.shape[1] // 2, 1), dtype=np.int16)
    noise = np.repeat(np.repeat(noise, 2, axis=0), 2, axis=1)[:c.shape[0], :c.shape[1]]
    return np.clip(c.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def sh_color_grade(c, tint):
    o = c.astype(np.float32)
    for i in range(3):
        o[..., i] *= tint[i]
    return np.clip(o, 0, 255).astype(np.uint8)


def sh_contrast(c, factor=1.2):
    return np.clip((c.astype(np.float32) - 128) * factor + 128, 0, 255).astype(np.uint8)


def sh_soft_focus(c, strength=0.25):
    sm = c[::2, ::2].astype(np.float32)
    p = np.pad(sm, ((1, 1), (1, 1), (0, 0)), mode="edge")
    bl = (p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:] +
          p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:] +
          p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]) / 9.0
    bl = np.repeat(np.repeat(bl, 2, axis=0), 2, axis=1)[:c.shape[0], :c.shape[1]]
    return np.clip(c * (1 - strength) + bl * strength, 0, 255).astype(np.uint8)


def sh_wave(c, t, freq=0.02, amp=6, axis="x"):
    h, w = c.shape[:2]
    out = c.copy()
    if axis == "x":
        for y in range(h):
            shift = int(amp * math.sin(y * freq + t * 3))
            if shift:
                out[y] = np.roll(c[y], shift, axis=0)
    return out


def warm_glow(cx=0.5, cy=0.7, radius=0.45, tint=(64, 26, 10), power=3.0) -> np.ndarray:
    """Resplandor radial cálido en píxeles (luz de fogata sobre la noche)."""
    Y = np.linspace(0, 1, VH)[:, None]
    X = np.linspace(0, 1, VW)[None, :]
    d = np.sqrt(((X - cx) * (VW / VH)) ** 2 + (Y - cy) ** 2)
    g = np.clip(1.0 - d / radius, 0, 1) ** power
    out = np.zeros((VH, VW, 3), dtype=np.float32)
    for i in range(3):
        out[..., i] = g * tint[i]
    return np.clip(out, 0, 255).astype(np.uint8)


class ShaderChain:
    def __init__(self):
        self.steps: List[Tuple[str, dict]] = []

    def add(self, name, **kw):
        self.steps.append((name, kw))
        return self

    def apply(self, canvas, f=None, t=0.0):
        for name, kw in self.steps:
            if name == "bloom":
                canvas = sh_bloom(canvas, kw.get("thr", 120), kw.get("strength", 0.55))
            elif name == "chromatic":
                canvas = sh_chromatic(canvas, kw.get("amt", 3))
            elif name == "scanlines":
                canvas = sh_scanlines(canvas, kw.get("intensity", 0.08), kw.get("spacing", 3))
            elif name == "grain":
                canvas = sh_grain(canvas, kw.get("amt", 8))
            elif name == "vignette":
                canvas = sh_vignette(canvas, kw.get("s", 0.22))
            elif name == "color_grade":
                canvas = sh_color_grade(canvas, kw.get("tint", (1, 1, 1)))
            elif name == "contrast":
                canvas = sh_contrast(canvas, kw.get("factor", 1.2))
            elif name == "soft_focus":
                canvas = sh_soft_focus(canvas, kw.get("strength", 0.25))
            elif name == "wave":
                canvas = sh_wave(canvas, t, kw.get("freq", 0.02), kw.get("amp", 6), kw.get("axis", "x"))
        return canvas


class FeedbackBuffer:
    def __init__(self):
        self.buf = None

    def apply(self, canvas, decay=0.85, blend="screen", opacity=0.4,
              transform=None, transform_amt=0.01):
        if self.buf is None:
            self.buf = canvas.astype(np.float32) / 255.0
            return canvas
        self.buf *= decay
        if transform == "shift_up":
            px = max(1, int(canvas.shape[0] * transform_amt))
            self.buf = np.roll(self.buf, -px, axis=0)
            self.buf[-px:] = 0
        elif transform == "zoom":
            h, w = self.buf.shape[:2]
            m, n = int(h * transform_amt), int(w * transform_amt)
            if m > 0 and n > 0:
                crop = np.clip(self.buf[m:-m, n:-n] * 255, 0, 255).astype(np.uint8)
                self.buf = np.array(
                    Image.fromarray(crop).resize((w, h), Image.BILINEAR)
                ).astype(np.float32) / 255.0
        out = blend_canvas(canvas, np.clip(self.buf * 255, 0, 255).astype(np.uint8), blend, opacity)
        self.buf = out.astype(np.float32) / 255.0
        return out


# ------------------------------------------------------------------ datos
def load_real_data() -> dict:
    """Ejecuta revetlla de verdad y cachea cifras + eventos (fuente de verdad)."""
    if DATA_CACHE.exists():
        try:
            return json.loads(DATA_CACHE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    def run(args: List[str]) -> dict:
        env = dict(os.environ, NO_COLOR="1")
        proc = subprocess.run(
            ["revetlla"] + args, capture_output=True, text=True, timeout=300, env=env
        )
        if proc.returncode != 0:
            return {}
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {}

    payload = run(["search", "--from", "2026-10-31", "--to", "2026-11-01", "--starting",
                   "--limit", "3", "--format", "json"])
    data = {"sources": [], "events": []}
    for key, info in (payload.get("sources") or {}).items():
        data["sources"].append({
            "id": key,
            "name": info.get("name", key),
            "count": info.get("count", 0),
            "status": info.get("status", "?"),
        })
    for ev in (payload.get("events") or [])[:3]:
        data["events"].append({
            "title": ev.get("title", ""),
            "city": ev.get("city") or "",
            "source": ev.get("source_name", ""),
            "dates": ev.get("dates", ""),
        })
    # Andorra destacada
    andorra = run(["search", "--from", "2026-10-26", "--to", "2026-11-02",
                   "--region", "andorra", "--limit", "2", "--format", "json"])
    data["andorra"] = [
        {"title": e.get("title", ""), "city": e.get("city") or ""}
        for e in (andorra.get("events") or [])[:2]
    ]
    DATA_CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


# ------------------------------------------------------------------ renderer
class Renderer:
    SIZES = {"sm": 10, "md": 16, "lg": 20, "xl": 26}

    def __init__(self):
        self.grids: Dict[str, GridLayer] = {}
        self.S: dict = {}

    def get_grid(self, key: str) -> GridLayer:
        if key not in self.grids:
            self.grids[key] = GridLayer(FONT_PATH, self.SIZES[key])
        return self.grids[key]


_AMBIENT = None


def ambient() -> np.ndarray:
    """Halo violeta de fondo: garantiza que ningún fotograma sea negro plano."""
    global _AMBIENT
    if _AMBIENT is None:
        Y = np.linspace(-1, 1, VH)[:, None]
        X = np.linspace(-1, 1, VW)[None, :]
        d = np.sqrt((X * 0.85) ** 2 + (Y * 1.15) ** 2)
        glow = np.clip(1.0 - d / 1.3, 0, 1) ** 2.0
        # luz cálida que sube desde la base; el violeta sólo queda arriba
        horizon = np.clip(1.0 - np.abs(Y - 0.95) / 0.85, 0, 1) ** 1.9
        night = np.clip(-Y, 0, 1) ** 1.4          # Y negativo = zona alta
        base = np.zeros((VH, VW, 3), dtype=np.float32)
        base[..., 0] = VIOLETA[0] * glow * 1.7 + horizon * 72 + night * 7 + 5
        base[..., 1] = VIOLETA[1] * glow * 1.5 + horizon * 34 + night * 5 + 2
        base[..., 2] = VIOLETA[2] * glow * 1.1 + horizon * 13 + night * 20 + 8
        _AMBIENT = np.clip(base, 0, 255).astype(np.uint8)
    return _AMBIENT


def _render_vf(g: GridLayer, val: np.ndarray, colors: np.ndarray, pal: str,
               threshold: float = 0.03) -> np.ndarray:
    mask = val > threshold
    ch = val2char(val, mask, pal)
    return g.render(ch, colors.astype(np.uint8))


# --------------------------------------------------------------- partículas
def update_embers(S, g, f, t, count=520, wind=0.0, heat=1.0, dt=1.0):
    """Brasas: emisión desde la base, flotabilidad, viento y parpadeo."""
    if "ex" not in S or len(S["ex"]) < 10:
        S["ex"] = []
        for _ in range(count):
            S["ex"].append({
                "x": random.gauss(g.cols * 0.5, g.cols * 0.07),
                "y": random.uniform(g.rows * 0.35, g.rows),
                "vy": random.uniform(0.35, 1.5),
                "vx": random.uniform(-0.25, 0.25),
                "life": random.uniform(0.2, 1.0),
                "ch": random.choice(PAL_ESPURNA[1:]),
                "tw": random.uniform(0, 6.28),
            })
    ch = np.full((g.rows, g.cols), " ", dtype="U1")
    co = np.zeros((g.rows, g.cols, 3), dtype=np.uint8)
    alive = []
    for p in S["ex"]:
        p["life"] -= 0.006 * dt
        p["y"] -= p["vy"] * dt * (0.7 + 0.9 * p["life"])
        p["x"] += (p["vx"] + math.sin(t * 3 + p["tw"]) * 0.5 + wind) * dt
        p["vy"] *= 0.999
        if p["life"] <= 0 or p["y"] < -2:
            continue
        alive.append(p)
        r, c = int(p["y"]), int(p["x"])
        if 0 <= r < g.rows and 0 <= c < g.cols:
            heatv = max(0.05, min(1.0, p["life"] * (0.55 + 0.45 * heat)))
            ch[r, c] = p["ch"]
            co[r, c] = COLORS_HEAT[min(len(COLORS_HEAT) - 1, int(heatv * (len(COLORS_HEAT) - 1)))]
    # reposición
    while len(alive) < count:
        alive.append({
            "x": random.gauss(g.cols * 0.5, g.cols * max(0.04, 0.1 * heat)),
            "y": g.rows + random.uniform(0, 4),
            "vy": random.uniform(0.35, 1.6) * heat,
            "vx": random.uniform(-0.3, 0.3),
            "life": random.uniform(0.35, 1.0),
            "ch": random.choice(PAL_ESPURNA[1:]),
            "tw": random.uniform(0, 6.28),
        })
    S["ex"] = alive
    return ch, co


# ------------------------------------------------------------------ escenas
def sc_nit(r: Renderer, f: dict, t: float, S: dict) -> np.ndarray:
    """Acto 1 — la noche: ascuas a la deriva y una chispa que prende."""
    progress = min(t / 4.2, 1.0)
    g_sm = r.get_grid("sm")
    g_md = r.get_grid("md")

    # fondo: niebla de brasa muy tenue (nunca negro plano)
    bg = vf_fbm(g_sm, f, t, S, octaves=3, freq=0.05, speed=0.08, bri=0.22)
    bg_col = heat_color(bg * 0.55)
    canvas = _render_vf(g_sm, bg, bg_col, PAL_CENDRA, 0.05)

    # chispa central que crece
    spark_r = 0.012 + progress * 0.05
    ring = vf_ring(g_md, 0.5, 0.78, spark_r, 0.006 + progress * 0.004)
    val = np.clip(ring * (0.8 + 0.2 * math.sin(t * 9)), 0, 1)
    canvas = blend_canvas(canvas, _render_vf(g_md, val, heat_color(val, 1.15), PAL_ESPURNA), "screen", 1.0)

    # ascuas subiendo
    ch_e, co_e = update_embers(S, g_sm, f, t, count=90, heat=0.25 + progress * 0.5)
    canvas = blend_canvas(canvas, g_sm.render(ch_e, co_e), "add", 0.9)

    # texto mínimo: la fecha
    g_lg = r.get_grid("lg")
    ch_t = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_t = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    label = "31 OCT"
    reveal = max(0, min(len(label), int((t - 1.2) * 6)))
    if reveal > 0:
        stamp_text(ch_t, co_t, label[:reveal], int(g_lg.rows * 0.24),
                   (g_lg.cols - len(label)) // 2, (255, 214, 120), spacing=1)
    canvas = blend_canvas(canvas, g_lg.render(ch_t, co_t), "screen", 0.85)
    return canvas


def sc_foguera(r: Renderer, f: dict, t: float, S: dict) -> np.ndarray:
    """Acto 2 — la foguera: el fuego crece, las brasas vuelan, el calor tiembla."""
    g_md = r.get_grid("md")
    g_sm = r.get_grid("sm")
    g_lg = r.get_grid("lg")
    progress = min(t / 11.0, 1.0)
    flare = 1.0 + 0.6 * math.exp(-((t - 10.2) ** 2) / 0.3)  # fogonazo final

    # --- humo: fBM violeta muy tenue subiendo (da profundidad al negro)
    smoke = np.clip(
        vf_fbm(g_sm, f, t, S, octaves=4, freq=0.05, speed=0.35, bri=0.5)
        * np.clip((g_sm.rr / g_sm.rows) - 0.1, 0, 1)
        * vf_ring(g_sm, 0.5, 0.35, 0.30, 0.22),
        0, 1,
    )
    smoke_cols = np.zeros((g_sm.rows, g_sm.cols, 3), dtype=np.uint8)
    smoke_cols[..., 0] = (smoke * 96).astype(np.uint8)
    smoke_cols[..., 1] = (smoke * 62).astype(np.uint8)
    smoke_cols[..., 2] = (smoke * 54).astype(np.uint8)
    canvas = _render_vf(g_sm, smoke, smoke_cols, PAL_CENDRA, 0.08)

    # --- fuego: grid fino (sm) para textura densa y orgánica
    fire_w = 0.30 + 0.22 * progress
    val = vf_brasa(g_sm, f, t, S, width=fire_w, turb=1.4 + progress * 0.9,
                   speed=26 + progress * 26) * flare
    jitter = (np.random.random(val.shape).astype(np.float32) - 0.5) * 0.06
    val = np.clip(val + jitter * val, 0, 1)
    canvas = blend_canvas(canvas, _render_vf(g_sm, val, heat_color(val, 1.0, power=1.7), PAL_BRASA, 0.035), "screen", 1.0)

    # --- lecho de ascuas y troncos (md: bloques más grandes)
    ch_b, co_b = ember_bed(g_md, t, warmth=0.7 + 0.5 * progress)
    canvas = blend_canvas(canvas, g_md.render(ch_b, co_b), "screen", 0.9)

    # --- brasas (add)
    ch_e, co_e = update_embers(S, g_sm, f, t, count=int(300 + 420 * progress),
                               heat=0.8 + progress * 0.7, wind=math.sin(t * 0.7) * 0.2)
    canvas = blend_canvas(canvas, g_sm.render(ch_e, co_e), "add", 1.0)

    # --- título que aparece al final del acto (esténcil de fuego, grid md)
    if t > 6.6:
        m = text_mask(g_md, "revetlla", 150, y_center=0.185)
        gate = np.clip((t - 6.6) / 2.0, 0, 1)
        ch_t = np.full((g_md.rows, g_md.cols), " ", dtype="U1")
        co_t = np.zeros((g_md.rows, g_md.cols, 3), dtype=np.uint8)
        heat_t = np.clip(m * 1.35, 0, 1) * (0.6 + 0.4 * gate)
        colors = heat_color(heat_t, 1.1)
        # relleno de bloque donde el esténcil es denso, brasa en los bordes
        solid = m > 0.55
        soft = (m > 0.22) & ~solid
        ch_t[solid] = "█"
        ch_t[soft] = "▓"
        co_t[solid] = colors[solid]
        co_t[soft] = colors[soft]
        # halo oscuro (feather) para que el título respire sobre la llama
        Y = np.linspace(0, 1, VH)[:, None]
        X = np.linspace(0, 1, VW)[None, :]
        dd = np.sqrt(((X - 0.5) * (VW / VH)) ** 2 + (Y - 0.185) ** 2)
        halo = np.clip(1.0 - dd / 0.34, 0, 1) ** 1.4 * gate * 0.72
        canvas = (canvas.astype(np.float32) * (1 - halo[..., None])).astype(np.uint8)
        canvas = blend_canvas(canvas, g_md.render(ch_t, co_t), "screen", gate)
    return canvas


def sc_sis_fonts(r: Renderer, f: dict, t: float, S: dict) -> np.ndarray:
    """Acto 3a — las seis fuentes se encienden como faroles con sus cifras reales."""
    g_md = r.get_grid("md")
    g_sm = r.get_grid("sm")
    g_lg = r.get_grid("lg")
    data = S.get("data", {"sources": []})
    sources = (data.get("sources") or [])[:6]
    n = max(len(sources), 1)

    # fondo: resplandor cálido + fuego bajo + rescoldos
    canvas = warm_glow(0.5, 0.72, 0.55, (70, 30, 12), 2.6)
    val = np.clip(vf_brasa(g_md, f, t, S, width=0.24, speed=24.0) * 0.8, 0, 1)
    canvas = blend_canvas(canvas, _render_vf(g_md, val, heat_color(val, 1.0), PAL_BRASA, 0.04), "screen", 1.0)
    # arco tenue que une los faroles
    arc = np.zeros((g_lg.rows, g_lg.cols), dtype=np.float32)
    for i in range(40):
        frac = i / 39
        ax = 0.13 + 0.74 * frac
        ay = 0.30 - 0.09 * math.sin(math.pi * frac) + 0.02 * math.sin(math.pi * frac * 2)
        arc = np.maximum(arc, vf_ring(g_lg, ax, ay, 0.004, 0.010, aspect=1.2))
    am = arc > 0.2
    ch_a = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_a = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    ch_a[am] = "─"
    co_a[am] = np.array((120, 56, 36), dtype=np.uint8)
    canvas = blend_canvas(canvas, g_lg.render(ch_a, co_a), "screen", 0.8)
    ch_e, co_e = update_embers(S, g_sm, f, t, count=170, heat=0.5)
    canvas = blend_canvas(canvas, g_sm.render(ch_e, co_e), "add", 0.85)

    # faroles en arco sobre la foguera
    ch_l = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_l = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    lit_count = 0
    for i, src in enumerate(sources):
        lit_at = 0.9 + i * 1.05
        level = float(np.clip((t - lit_at) / 0.6, 0, 1))
        frac = (i + 0.5) / n
        cx = 0.13 + 0.74 * frac
        cy = 0.30 - 0.09 * math.sin(math.pi * frac) + 0.02 * math.sin(math.pi * frac * 2)
        if level <= 0:
            # farol apagado: solo el aro tenue
            ring = vf_ring(g_lg, cx, cy, 0.062, 0.012, aspect=1.2)
            mk = ring > 0.25
            ch_l[mk] = "·"
            co_l[mk] = np.array((70, 40, 50), dtype=np.uint8)
            continue
        lit_count += 1
        flick = 0.82 + 0.18 * math.sin(t * 8 + i * 1.7)
        ring = vf_ring(g_lg, cx, cy, 0.066 + 0.008 * level, 0.013, aspect=1.2)
        mk = (ring * level * flick) > 0.18
        ch_l[mk] = "○"
        co_l[mk] = np.array(COLORS_HEAT[min(8, 5 + i % 3)], dtype=np.uint8)
        core = vf_ring(g_lg, cx, cy, 0.012, 0.010, aspect=1.2) * level
        cm = core > 0.35
        ch_l[cm] = "●"
        co_l[cm] = np.array((255, 248, 214), dtype=np.uint8)

        # etiqueta: nombre corto + cifra real de eventos
        short = src["name"].replace(".cat", "").replace(".com", "").replace("agenda.cultura.gencat", "gencat")
        label = f"{short} {src['count']}"
        row = int(cy * g_lg.rows) + 4
        col = int(cx * g_lg.cols) - len(label) // 2
        stamp_text(ch_l, co_l, label, row, col, (255, 222, 148))
        if level >= 1.0:
            stamp_text(ch_l, co_l, "▔" * len(label), row + 1, col, (150, 74, 44))
    canvas = blend_canvas(canvas, g_lg.render(ch_l, co_l), "screen", 1.0)

    # contador: cuántas fuentes encendidas
    ch_c = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_c = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    head = f"{lit_count}/{n} fuentes encendidas"
    stamp_text(ch_c, co_c, head, int(g_lg.rows * 0.16),
               (g_lg.cols - len(head)) // 2, (255, 200, 120))
    canvas = blend_canvas(canvas, g_lg.render(ch_c, co_c), "screen", 0.9)
    return canvas


def sc_agenda(r: Renderer, f: dict, t: float, S: dict) -> np.ndarray:
    """Acto 3b — los eventos reales, escritos sobre brasa."""
    g_md = r.get_grid("md")
    g_sm = r.get_grid("sm")
    g_lg = r.get_grid("lg")
    data = S.get("data", {"events": []})
    events = data.get("events") or []

    # fondo: resplandor + rescoldo + lluvia de chispas
    canvas = warm_glow(0.5, 0.55, 0.62, (58, 26, 12), 2.2)
    bg = vf_fbm(g_sm, f, t, S, octaves=3, freq=0.06, speed=0.25, bri=0.34)
    canvas = blend_canvas(canvas, _render_vf(g_sm, bg, heat_color(bg * 0.75), PAL_CENDRA, 0.04), "screen", 0.9)
    smolder = vf_brasa(g_md, f, t, S, width=0.13, turb=1.0, speed=12.0) * 0.35
    canvas = blend_canvas(canvas, _render_vf(g_md, np.clip(smolder, 0, 1), heat_color(smolder, 0.7), PAL_BRASA, 0.05), "screen", 0.6)
    ch_e, co_e = update_embers(S, g_sm, f, t, count=120, heat=0.35)
    canvas = blend_canvas(canvas, g_sm.render(ch_e, co_e), "add", 0.6)

    # eventos reales, uno a uno
    ch_t = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_t = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    start_row = int(g_lg.rows * 0.26)
    for i, ev in enumerate(events[:3]):
        appear = 0.6 + i * 1.5
        if t < appear:
            continue
        typed = int((t - appear) * 42)
        title = ev["title"][:44]
        city = ev["city"][:16]
        head = f"› {title}"
        sub = f"   {city} · {ev['source']}"
        stamp_text(ch_t, co_t, head[:typed], start_row + i * 5, 6, (255, 236, 200))
        if typed > len(head):
            stamp_text(ch_t, co_t, sub[: max(0, typed - len(head))],
                       start_row + i * 5 + 1, 8, (196, 110, 60))

    canvas = blend_canvas(canvas, g_lg.render(ch_t, co_t), "screen", 0.95)

    # pie: la fuente siempre citada
    ch_f = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_f = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    foot = "fuente y enlace en cada evento"
    if t > 3.2:
        stamp_text(ch_f, co_f, foot, g_lg.rows - 3, (g_lg.cols - len(foot)) // 2, (150, 90, 60))
    canvas = blend_canvas(canvas, g_lg.render(ch_f, co_f), "screen", 0.85)
    return canvas


def sc_carta(r: Renderer, f: dict, t: float, S: dict) -> np.ndarray:
    """Acto final — el nombre en fuego ASCII + senyera + instalación."""
    g_sm = r.get_grid("sm")
    g_lg = r.get_grid("lg")
    g_md = r.get_grid("md")
    progress = min(t / 6.0, 1.0)

    # fondo tenue
    bg = vf_fbm(g_sm, f, t, S, octaves=3, freq=0.05, speed=0.1, bri=0.2)
    canvas = _render_vf(g_sm, bg, heat_color(bg * 0.5), PAL_CENDRA, 0.05)

    # nombre: esténcil de fuego (máscara de texto grande sobre el campo de brasa)
    mask = text_mask(g_sm, "revetlla", 190, y_center=0.36)
    fire = vf_brasa(g_sm, f, t, S, width=0.62, turb=2.4, speed=30.0)
    # el fuego "entra" en las letras: borde caliente + relleno
    edge = np.clip(np.abs(np.gradient(mask)[0]) + np.abs(np.gradient(mask)[1]), 0, 1)
    val = np.clip(mask * (0.55 + fire * 0.9) + edge * 1.1 * (0.4 + progress), 0, 1)
    canvas = blend_canvas(canvas, _render_vf(g_sm, val, heat_color(val, 1.08), PAL_BRASA, 0.04), "screen", 1.0)

    # brasas ascendiendo por detrás del nombre
    ch_e, co_e = update_embers(S, g_sm, f, t, count=260, heat=0.8)
    canvas = blend_canvas(canvas, g_sm.render(ch_e, co_e), "add", 0.7)

    # senyera: barra con 4 franjas rojas que se dibuja de izquierda a derecha
    ch_b = np.full((g_md.rows, g_md.cols), " ", dtype="U1")
    co_b = np.zeros((g_md.rows, g_md.cols, 3), dtype=np.uint8)
    bar_row = int(g_md.rows * 0.755)
    bar_rows = 2
    bar_w = int(g_md.cols * 0.34)
    x0 = (g_md.cols - bar_w) // 2
    fill = int(bar_w * min(1.0, max(0.0, (t - 1.6) / 1.6)))
    for dy in range(bar_rows):
        for x in range(x0, x0 + fill):
            idx = x - x0
            band = (idx * 8) // max(bar_w, 1)
            color = SENYERA_RED if band % 2 == 1 else SENYERA_YELLOW
            ch_b[bar_row + dy, x] = "█" if dy == 0 else "▒"
            co_b[bar_row + dy, x] = color
    canvas = blend_canvas(canvas, g_md.render(ch_b, co_b), "screen", 1.0)

    # instalación y repo
    ch_t = np.full((g_lg.rows, g_lg.cols), " ", dtype="U1")
    co_t = np.zeros((g_lg.rows, g_lg.cols, 3), dtype=np.uint8)
    cmd = "uv tool install revetlla"
    if t > 2.2:
        shown = int((t - 2.2) * 30)
        stamp_text(ch_t, co_t, cmd[:shown], int(g_lg.rows * 0.855),
                   (g_lg.cols - len(cmd)) // 2, (255, 226, 150))
    if t > 3.6:
        repo = "github.com/AlPeFe/revetlla"
        stamp_text(ch_t, co_t, repo, int(g_lg.rows * 0.925),
                   (g_lg.cols - len(repo)) // 2, (150, 150, 190))
    canvas = blend_canvas(canvas, g_lg.render(ch_t, co_t), "screen", 0.95)
    return canvas


# ------------------------------------------------------------------ escenas/tabla
SCENES = [
    {"start": 0.0, "end": 4.2, "name": "nit", "fx": sc_nit, "gamma": 0.8,
     "shaders": [("bloom", {"thr": 110, "strength": 0.7}), ("vignette", {"s": 0.22}),
                 ("grain", {"amt": 5})],
     "feedback": None},
    {"start": 4.2, "end": 15.2, "name": "foguera", "fx": sc_foguera, "gamma": 0.62,
     "shaders": [("bloom", {"thr": 130, "strength": 0.38}), ("chromatic", {"amt": 1}),
                 ("color_grade", {"tint": (1.07, 0.95, 0.80)}),
                 ("vignette", {"s": 0.16}), ("grain", {"amt": 5})],
     "feedback": {"decay": 0.55, "blend": "add", "opacity": 0.18,
                  "transform": "shift_up", "transform_amt": 0.012}},
    {"start": 15.2, "end": 22.4, "name": "sis_fonts", "fx": sc_sis_fonts, "gamma": 0.8,
     "shaders": [("bloom", {"thr": 120, "strength": 0.55}), ("scanlines", {"intensity": 0.05}),
                 ("vignette", {"s": 0.24}), ("grain", {"amt": 5})],
     "feedback": {"decay": 0.6, "blend": "add", "opacity": 0.12,
                  "transform": "shift_up", "transform_amt": 0.008}},
    {"start": 22.4, "end": 26.6, "name": "agenda", "fx": sc_agenda, "gamma": 0.85,
     "shaders": [("bloom", {"thr": 130, "strength": 0.5}), ("contrast", {"factor": 1.1}),
                 ("vignette", {"s": 0.26}), ("grain", {"amt": 6})],
     "feedback": None},
    {"start": 26.6, "end": 31.0, "name": "carta", "fx": sc_carta, "gamma": 0.78,
     "shaders": [("bloom", {"thr": 105, "strength": 0.8}), ("chromatic", {"amt": 1}),
                 ("vignette", {"s": 0.2}), ("grain", {"amt": 5})],
     "feedback": {"decay": 0.5, "blend": "add", "opacity": 0.14,
                  "transform": "shift_up", "transform_amt": 0.006}},
]

TRANSITION = 0.35  # segundos de crossfade entre escenas


def scene_at(t: float):
    cur = SCENES[0]
    for sc in SCENES:
        if t >= sc["start"]:
            cur = sc
    return cur


def synth_features(t: float) -> dict:
    """Features sintéticas (no hay audio): pulso de llama y energía."""
    return {
        "rms": 0.45 + 0.18 * math.sin(t * 1.7),
        "bass": 0.5 + 0.2 * math.sin(t * 2.3 + 1.0),
        "sub": 0.4 + 0.15 * math.sin(t * 3.1),
        "cent": 0.5 + 0.1 * math.sin(t * 0.9),
        "beat": 1.0 if (t * 2) % 1 < 0.08 else 0.0,
        "bdecay": max(0.0, 1.0 - ((t * 2) % 1) * 1.6),
    }


def render_scene_canvas(scene, t_global: float, r: Renderer, fb: FeedbackBuffer | None) -> np.ndarray:
    f = synth_features(t_global)
    t_local = t_global - scene["start"]
    canvas = scene["fx"](r, f, t_local, r.S)
    canvas = tonemap(canvas, gamma=scene.get("gamma", 0.75))
    canvas = blend_canvas(canvas, ambient(), "add", 0.9)
    cfg = scene.get("feedback")
    if cfg and fb is not None:
        canvas = fb.apply(canvas, **cfg)
    chain = ShaderChain()
    for name, kw in scene.get("shaders", []):
        chain.add(name, **kw)
    return chain.apply(canvas, f=f, t=t_global)


def render_frame(t: float, r: Renderer, fbs: Dict[str, FeedbackBuffer]) -> np.ndarray:
    scene = scene_at(t)
    canvas = render_scene_canvas(scene, t, r, fbs.get(scene["name"]))
    # crossfade con la escena anterior al principio de cada corte
    idx = SCENES.index(scene)
    if idx > 0 and (t - scene["start"]) < TRANSITION:
        prev = SCENES[idx - 1]
        prev_canvas = render_scene_canvas(prev, t, r, fbs.get(prev["name"]))
        blend = (t - scene["start"]) / TRANSITION
        canvas = np.clip(prev_canvas * (1 - blend) + canvas * blend, 0, 255).astype(np.uint8)
    return canvas


# --------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Vídeo ASCII de revetlla")
    ap.add_argument("--test-frames", action="store_true", help="guarda PNGs de prueba")
    ap.add_argument("--only-mp4", action="store_true")
    ap.add_argument("--out", default="ascii-promo")
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--gif-width", type=int, default=560)
    args = ap.parse_args(argv)

    duration = args.duration or DURATION
    data = load_real_data()
    log(f"Datos reales: {len(data.get('sources', []))} fuentes, {len(data.get('events', []))} eventos")
    for s in data.get("sources", []):
        log(f"   · {s['name']}: {s['count']}")

    r = Renderer()
    r.S["data"] = data
    r.S["colors_heat"] = COLORS_HEAT
    fbs = {sc["name"]: FeedbackBuffer() for sc in SCENES if sc.get("feedback")}
    random.seed(20261031)

    if args.test_frames:
        outdir = Path(tempfile.mkdtemp(prefix="revetlla-ascii-"))
        for t in (1.0, 3.4, 7.0, 12.0, 17.0, 20.5, 24.5, 29.0):
            img = render_frame(t, r, fbs)
            p = outdir / f"frame_{t:05.1f}.png"
            Image.fromarray(img).save(p)
            log(f"  {p}  mean={img.astype(float).mean():.1f}")
        log(f"frames en {outdir}")
        return 0

    n_frames = int(duration * FPS)
    out_mp4 = ASSETS / f"{args.out}.mp4"
    out_gif = ASSETS / f"{args.out}.gif"
    ASSETS.mkdir(exist_ok=True)

    ffmpeg = "ffmpeg"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
           "-c:v", "libx264", "-preset", "medium", "-crf", str(CRF),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4)]
    err_path = out_mp4.with_suffix(".ffmpeg.log")
    err_fh = open(err_path, "w")
    pipe = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)

    log(f"Renderizando {n_frames} fotogramas ({duration:.1f}s a {FPS} fps)…")
    try:
        for fi in range(n_frames):
            t = fi / FPS
            canvas = render_frame(t, r, fbs)
            pipe.stdin.write(canvas.tobytes())
            if fi % 60 == 0:
                log(f"  {fi}/{n_frames}  t={t:5.1f}s  mean={canvas.astype(float).mean():5.1f}")
    finally:
        pipe.stdin.close()
        pipe.wait()
        err_fh.close()

    if pipe.returncode != 0:
        log(f"ffmpeg falló (ver {err_path})")
        return 1
    log(f"✓ {out_mp4.relative_to(ROOT)}  ({out_mp4.stat().st_size / 1e6:.1f} MB)")

    if not args.only_mp4:
        gif_cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(out_mp4), "-vf",
                   f"fps=6,scale={args.gif_width}:-1:flags=area,split[a][b];"
                   "[a]palettegen=max_colors=48:stats_mode=diff[p];"
                   "[b][p]paletteuse=dither=none",
                   "-loop", "0", str(out_gif)]
        subprocess.run(gif_cmd, check=True)
        log(f"✓ {out_gif.relative_to(ROOT)}  ({out_gif.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

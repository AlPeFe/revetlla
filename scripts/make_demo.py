#!/usr/bin/env python3
"""Genera el vídeo de presentación de revetlla (assets/demo.mp4 + assets/demo.gif).

Qué hace
--------
1. Ejecuta de verdad los comandos del guion (`revetlla …`) y captura su salida.
2. La "reproduce" en un terminal simulado (Pillow) con efecto de tecleo y
   aparición progresiva de líneas, respetando los colores de marca.
3. Ensambla los fotogramas con ffmpeg (H.264 + GIF optimizado).

Requisitos (solo para generar el vídeo, no para usar revetlla):
    - ffmpeg en el PATH
    - Pillow:  uv run --with pillow python scripts/make_demo.py
    - fuente DejaVu Sans Mono (paquete fonts-dejavu en Debian/Ubuntu)

Uso:
    cd revetlla && uv run --with pillow python scripts/make_demo.py
    # opciones: --width 1280 --height 720 --only-mp4 --keep-frames
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

# ----------------------------------------------------------------- paleta marca
BG = (12, 10, 30)
BG_SOFT = (20, 16, 45)
CHROME = (28, 22, 54)
BORDER = (58, 47, 92)
FG = (238, 232, 224)
DIM = (140, 132, 160)
ACCENT = (255, 201, 60)      # groc foc
EMBER = (255, 138, 31)       # taronja
RED = (228, 50, 43)          # vermell senyera
GREEN = (126, 214, 143)
CYAN = (126, 199, 214)
URL = (150, 170, 210)

PROMPT_USER = "polaper@pol"
PROMPT_PATH = "~/projects/revetlla"
PROMPT = f"{PROMPT_USER} {PROMPT_PATH} ❯ "

# ------------------------------------------------------------------- guion
SCENES: List[Tuple[str, List[str]]] = [
    (
        "revetlla",
        [],
    ),
    (
        "revetlla sources",
        [],
    ),
    (
        "revetlla search --from 2026-10-31 --to 2026-11-01 --starting --limit 3",
        [],
    ),
    (
        "revetlla search --days 3 --where girona --format table --no-url",
        [],
    ),
    (
        "revetlla search --from 2026-10-26 --to 2026-11-02 --region andorra --limit 3",
        [],
    ),
]

MAX_LINES = 21
MAX_COLS = 104


@dataclass
class Frame:
    image: Image.Image
    duration: float


# ---------------------------------------------------------------- utilidades
def find_font(bold: bool = False) -> Path:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf" if bold
        else "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return Path(c)
    out = subprocess.run(
        ["fc-match", "-f", "%{file}", "monospace:bold" if bold else "monospace"],
        capture_output=True, text=True,
    ).stdout.strip()
    if out and Path(out).exists():
        return Path(out)
    raise SystemExit("No encuentro una fuente monoespaciada (instala fonts-dejavu).")


EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\uFE0F\u200d]"
)


def sanitize(text: str) -> str:
    """Quita emojis (DejaVu no los tiene) y normaliza anchos raros."""
    text = EMOJI_RE.sub("", text)
    return text.replace("\u00a0", " ").replace("\t", "    ")


def clip(text: str, width: int = MAX_COLS) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def tidy(line: str) -> str:
    """Adapta el markdown al terminal: sin sintaxis de enlaces y URLs cortas."""
    line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", line)
    line = re.sub(
        r"https?://\S+",
        lambda m: m.group(0) if len(m.group(0)) <= 64 else m.group(0)[:61] + "…",
        line,
    )
    return line.strip()


def beautify(lines: Sequence[str]) -> List[str]:
    # el recorte por anchura lo hace wrap_lines() con el ancho real del lienzo
    return [tidy(line) for line in lines]


def run_cmd(cmd: str) -> List[str]:
    """Ejecuta el comando de verdad y devuelve su salida ya saneada."""
    env = dict(os.environ, NO_COLOR="1", COLUMNS=str(MAX_COLS), TERM="dumb")
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180
        )
        out = proc.stdout or proc.stderr
    except Exception as exc:  # noqa: BLE001
        out = f"[demo] error ejecutando el comando: {exc}"
    lines = [sanitize(line.rstrip()) for line in out.splitlines()]
    return paginate(beautify(lines))


def paginate(lines: List[str]) -> List[str]:
    """Recorta la salida a lo que cabe en pantalla, indicando lo omitido."""
    lines = [line for line in lines if line.strip()]
    if len(lines) <= MAX_LINES:
        return lines
    kept = lines[: MAX_LINES - 1]
    kept.append(f"… (+{len(lines) - len(kept)} líneas; salida completa con --format md|json)")
    return kept


def wrap_lines(lines: Sequence[str], cols: int) -> List[str]:
    """Envuelve las líneas largas como haría un terminal real.

    Garantiza progreso: cada iteración consume al menos ``cols // 2`` caracteres,
    así que nunca puede entrar en bucle (bug detectado en la primera versión).
    """
    cols = max(cols, 24)
    out: List[str] = []
    for line in lines:
        rest = line.rstrip()
        if len(rest) <= cols:
            out.append(rest)
            continue
        first = True
        while len(rest) > cols:
            window = rest[:cols]
            cut = window.rfind(" ")
            if cut < cols // 2:  # sin espacios razonables: corte duro
                cut = cols
            chunk, rest = rest[:cut].rstrip(), rest[cut:].lstrip()
            out.append(chunk if first else "  " + chunk)
            first = False
        out.append(("  " if not first else "") + rest)
    return out


# --------------------------------------------------------------- render base
class Terminal:
    def __init__(self, width: int, height: int, font_size: int = 17) -> None:
        self.w, self.h = width, height
        self.font = ImageFont.truetype(str(find_font(False)), font_size)
        self.font_bold = ImageFont.truetype(str(find_font(True)), font_size)
        self.line_h = int(font_size * 1.55)
        self.pad_x = 44
        self.top = 96
        self.chrome_h = 44
        try:
            self.char_w = self.font.getlength("M")
        except AttributeError:  # pragma: no cover
            self.char_w = font_size * 0.6
        self.max_cols = int((self.w - 2 * self.pad_x) / self.char_w)
        self._base_cache: Dict[str, Image.Image] = {}

    # ------------------------------------------------------------------ fondo
    def base(self, title: str = "revetlla") -> Image.Image:
        cached = self._base_cache.get(title)
        if cached is not None:
            return cached.copy()
        img = Image.new("RGB", (self.w, self.h), BG)
        d = ImageDraw.Draw(img)
        # halo cálido abajo a la izquierda (brasa)
        for i in range(140, 0, -4):
            alpha = int(10 * (1 - i / 140))
            d.ellipse(
                [ -260 - i, self.h - 300 - i, 260 + i, self.h - 300 + i],
                fill=(BG[0] + alpha * 6, BG[1] + alpha * 2, BG[2] + alpha),
            )
        # barra de ventana
        d.rounded_rectangle(
            [24, 24, self.w - 24, self.h - 24], radius=18, fill=BG_SOFT, outline=BORDER, width=2
        )
        d.rounded_rectangle([24, 24, self.w - 24, 24 + self.chrome_h], radius=18, fill=CHROME)
        d.rectangle([24, 24 + self.chrome_h // 2, self.w - 24, 24 + self.chrome_h], fill=CHROME)
        for i, color in enumerate(((255, 95, 86), (254, 188, 46), (40, 200, 64))):
            cx = 52 + i * 26
            d.ellipse([cx - 7, 39, cx + 7, 53], fill=color)
        tw = d.textlength(title, font=self.font)
        d.text(((self.w - tw) / 2, 34), title, font=self.font, fill=DIM)
        self._base_cache[title] = img
        return img.copy()

    # ------------------------------------------------------------- escritura
    def draw_line(self, draw: ImageDraw.ImageDraw, y: int, text: str) -> None:
        """Dibuja una línea aplicando un coloreado ligero según el contenido."""
        x = self.pad_x
        if text.startswith("## "):
            draw.text((x, y), text[3:], font=self.font_bold, fill=ACCENT)
            return
        if text.startswith("### "):
            draw.text((x, y), text[4:], font=self.font_bold, fill=EMBER)
            return
        if text.startswith("|") and set(text) <= set("|- "):
            draw.text((x, y), text, font=self.font, fill=(72, 60, 104))
            return
        if text.startswith("|"):
            font = self.font_bold if "Fuente" in text or "FECHA" in text else self.font
            color = CYAN if font is self.font_bold else FG
            draw.text((x, y), text, font=font, fill=color)
            return
        if text.startswith("- **[") or text.startswith("* **["):
            self._draw_link_line(draw, x, y, text)
            return
        if "revetlla" in text and text.strip().startswith("revetlla"):
            draw.text((x, y), text, font=self.font_bold, fill=ACCENT)
            return
        if text.startswith("[revetlla]") or text.startswith("…"):
            draw.text((x, y), text, font=self.font, fill=DIM)
            return
        if text.startswith("{") or text.startswith("}") or text.lstrip().startswith('"'):
            draw.text((x, y), text, font=self.font, fill=CYAN)
            return
        draw.text((x, y), text, font=self.font, fill=FG)

    def _draw_link_line(self, draw: ImageDraw.ImageDraw, x: int, y: int, text: str) -> None:
        """'- **[Título](url)** — meta' con título en negrita y meta atenuada."""
        m = re.match(r"^[-*]\s+\*\*\[(?P<title>.+?)\]\((?P<url>[^)]+)\)\*\*(?P<rest>.*)$", text)
        if not m:
            draw.text((x, y), text, font=self.font, fill=FG)
            return
        draw.text((x, y), "• ", font=self.font_bold, fill=EMBER)
        cx = x + 2 * self.char_w
        title = m.group("title")
        title = clip(title, 58)
        draw.text((cx, y), title, font=self.font_bold, fill=FG)
        cx += len(title) * self.char_w
        rest = m.group("rest")
        if rest:
            draw.text((cx, y), clip(" " + rest.strip(), self.max_cols - 60), font=self.font, fill=DIM)

    def render(self, title: str, lines: Sequence[Tuple[str, str]], cursor: bool = True) -> Image.Image:
        """lines = [(kind, text)] con kind en {'prompt','out'}."""
        img = self.base(title)
        d = ImageDraw.Draw(img)
        y = self.top
        cursor_pos: Tuple[float, int] = (self.pad_x + 2 * self.char_w, self.top)
        for kind, text in lines:
            if kind == "prompt":
                d.text((self.pad_x, y), "❯", font=self.font_bold, fill=GREEN)
                draw_x = self.pad_x + 2 * self.char_w
                if text.startswith("revetlla"):
                    d.text((draw_x, y), "revetlla", font=self.font_bold, fill=GREEN)
                    draw_x += len("revetlla") * self.char_w
                    d.text((draw_x, y), text[len("revetlla"):], font=self.font, fill=FG)
                else:
                    d.text((draw_x, y), text, font=self.font_bold, fill=GREEN)
                cursor_pos = (self.pad_x + 2 * self.char_w + self.font.getlength(text), y)
            else:
                self.draw_line(d, y, text)
                cursor_pos = (self.pad_x + self.font.getlength(text), y)
            y += self.line_h
        if cursor:
            cx, cy = cursor_pos
            cx = min(cx, self.w - self.pad_x - self.char_w)
            d.rectangle(
                [cx + 2, cy + 2, cx + 2 + self.char_w, cy + self.line_h - 4],
                fill=ACCENT,
            )
        return img


def closing_card(width: int, height: int) -> Image.Image:
    """Cartela final: logo, claim e instalación."""
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    for i in range(320, 0, -6):
        alpha = max(0, int(18 * (1 - i / 320)))
        d.ellipse(
            [width / 2 - i, height / 2 - i - 40, width / 2 + i, height / 2 + i - 40],
            fill=(BG[0] + alpha * 7, BG[1] + alpha * 3, BG[2] + alpha),
        )
    logo_path = ASSETS / "icon.png"
    if logo_path.exists():
        resample = getattr(Image, "Resampling", Image).LANCZOS
        logo = Image.open(logo_path).convert("RGBA").resize((300, 300), resample)
        img.paste(logo, (int(width / 2 - 150), 70), logo)
    bold = ImageFont.truetype(str(find_font(True)), 60)
    regular = ImageFont.truetype(str(find_font(False)), 26)
    mono = ImageFont.truetype(str(find_font(False)), 28)
    title = "revetlla"
    tw = d.textlength(title, font=bold)
    d.text(((width - tw) / 2, 392), title, font=bold, fill=FG)
    claim = "la agenda de Catalunya i Andorra, encesa d'una vegada"
    cw = d.textlength(claim, font=regular)
    d.text(((width - cw) / 2, 470), claim, font=regular, fill=DIM)
    cmd = "uv tool install revetlla   ·   revetlla search --days 3"
    kw = d.textlength(cmd, font=mono)
    box = [width / 2 - kw / 2 - 24, 528, width / 2 + kw / 2 + 24, 588]
    d.rounded_rectangle(box, radius=14, fill=(24, 18, 48), outline=BORDER, width=2)
    d.text(((width - kw) / 2, 542), cmd, font=mono, fill=ACCENT)
    repo = "github.com/AlPeFe/revetlla"
    rw = d.textlength(repo, font=regular)
    d.text(((width - rw) / 2, 620), repo, font=regular, fill=URL)
    return img


# ------------------------------------------------------------------- montaje
def build_frames(width: int, height: int, font_size: int, captures: List[List[str]]) -> List[Frame]:
    term = Terminal(width, height, font_size)
    frames: List[Frame] = []
    title = "revetlla — agenda de Catalunya i Andorra"
    room = int((height - term.top - 46) / term.line_h)

    # escena 0: banner
    frames.append(Frame(term.base(title), 1.6))

    for (cmd, _), raw_output in zip(SCENES, captures):
        output = wrap_lines(raw_output, term.max_cols)
        if len(output) > room - 1:
            output = output[: room - 2] + [f"… (+{len(output) - room + 2} líneas más)"]
        header: List[Tuple[str, str]] = []
        for i in range(2, len(cmd) + 1, 2):
            frames.append(
                Frame(term.render(title, header + [("prompt", cmd[:i])], cursor=True), 0.055)
            )
        frames.append(Frame(term.render(title, header + [("prompt", cmd)], cursor=False), 0.35))

        body: List[Tuple[str, str]] = [("prompt", cmd)]
        for i in range(0, len(output), 2):
            chunk = output[i : i + 2]
            body.extend(("out", line) for line in chunk)
            frames.append(Frame(term.render(title, body, cursor=True), 0.085))
        body = [("prompt", cmd)] + [("out", line) for line in output]
        frames.append(Frame(term.render(title, body, cursor=True), 2.2))
        # limpia la pantalla antes del siguiente comando
        frames.append(Frame(term.base(title), 0.35))

    frames.append(Frame(closing_card(width, height), 4.0))
    return frames


def encode(frames: List[Frame], out_mp4: Path, out_gif: Path, fps: int = 30,
           make_gif: bool = True, keep_frames: bool = False) -> None:
    ffmpeg = shutil.which("ffmpeg") or "/home/polaper/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin/ffmpeg"
    tmp = Path(tempfile.mkdtemp(prefix="revetlla-demo-"))
    concat = tmp / "concat.txt"
    lines = []
    for idx, frame in enumerate(frames):
        p = tmp / f"f{idx:05d}.png"
        frame.image.save(p, compress_level=1)
        lines.append(f"file '{p}'\nduration {frame.duration:.3f}\n")
    lines.append(f"file '{tmp / f'f{len(frames) - 1:05d}.png'}\n")
    concat.write_text("".join(lines), encoding="utf-8")

    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat),
        "-fps_mode", "cfr", "-r", str(fps),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    print(f"✓ {out_mp4.relative_to(ROOT)}  ({out_mp4.stat().st_size / 1e6:.1f} MB)")

    if make_gif:
        gif_cmd = [
            ffmpeg, "-y", "-loglevel", "error", "-i", str(out_mp4),
            "-vf",
            "fps=11,scale=960:-1:flags=lanczos,split[a][b];"
            "[a]palettegen=max_colors=160:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=3",
            "-loop", "0", str(out_gif),
        ]
        subprocess.run(gif_cmd, check=True)
        print(f"✓ {out_gif.relative_to(ROOT)}  ({out_gif.stat().st_size / 1e6:.1f} MB)")

    if keep_frames:
        print(f"fotogramas en {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Genera el vídeo demo de revetlla")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--font-size", type=int, default=16)
    ap.add_argument("--only-mp4", action="store_true")
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args(list(argv) if argv is not None else None)

    ASSETS.mkdir(exist_ok=True)
    print("Capturando salida real de los comandos…")
    captures = []
    for cmd, _ in SCENES:
        out = run_cmd(cmd)
        print(f"  · {cmd}  → {len(out)} líneas")
        captures.append(out)

    print("Renderizando fotogramas…")
    frames = build_frames(args.width, args.height, args.font_size, captures)
    print(f"  {len(frames)} fotogramas · {sum(f.duration for f in frames):.1f}s")

    encode(
        frames,
        ASSETS / "demo.mp4",
        ASSETS / "demo.gif",
        make_gif=not args.only_mp4,
        keep_frames=args.keep_frames,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

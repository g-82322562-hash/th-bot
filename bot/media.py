"""Generates the post visuals.

- image: 1080x1350 (4:5) product card: product photo + hook + price badge.
- video: 1080x1920 (9:16) ~10s MP4 slideshow with slow zoom, text overlays and
  a silent AAC track (H.264/AAC is what Threads accepts). Needs ffmpeg.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .scrape import download_image

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _load_images(urls: list[str], local: list[str] | None = None) -> list[Image.Image]:
    out = []
    for path in local or []:
        try:
            out.append(Image.open(path).convert("RGB"))
        except OSError:
            pass
    for u in urls:
        data = download_image(u)
        if not data:
            continue
        try:
            out.append(Image.open(io.BytesIO(data)).convert("RGB"))
        except OSError:
            continue
    return out


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _draw_text_block(img: Image.Image, text: str, y: int, size: int, color, max_w: int,
                     center=True, max_lines=3) -> int:
    d = ImageDraw.Draw(img)
    font = _font(size)
    lines = _wrap(d, text, font, max_w)[:max_lines]
    for line in lines:
        w = d.textlength(line, font=font)
        x = (img.width - w) / 2 if center else (img.width - max_w) / 2
        # soft shadow for legibility on photos
        d.text((x + 3, y + 3), line, font=font, fill=(0, 0, 0))
        d.text((x, y), line, font=font, fill=color)
        y += int(size * 1.2)
    return y


def _price_badge(img: Image.Image, price: str, accent, y: int) -> None:
    d = ImageDraw.Draw(img)
    font = _font(54)
    w = d.textlength(price, font=font)
    pad = 28
    x0 = (img.width - w) / 2 - pad
    d.rounded_rectangle([x0, y, x0 + w + 2 * pad, y + 90], radius=45, fill=accent)
    d.text((x0 + pad, y + 16), price, font=font, fill=(255, 255, 255))


def _blur_bg(photo: Image.Image, box: tuple[int, int], bg) -> Image.Image:
    blurred = ImageOps.fit(photo, box).filter(ImageFilter.GaussianBlur(40))
    return Image.blend(blurred, Image.new("RGB", box, bg), 0.55)


def _fit_photo(photo: Image.Image, box: tuple[int, int], bg) -> Image.Image:
    """Product photo centred on a blurred version of itself (no ugly crops)."""
    canvas = _blur_bg(photo, box, bg)
    fg = ImageOps.contain(photo, (int(box[0] * 0.86), int(box[1] * 0.86)))
    canvas.paste(fg, ((box[0] - fg.width) // 2, (box[1] - fg.height) // 2))
    return canvas


def _price_str(product: dict) -> str | None:
    if not product.get("price"):
        return None
    cur = product.get("currency") or ""
    cur = {"MYR": "RM", "USD": "$", "SGD": "S$"}.get(cur, cur)
    return f"{cur}{product['price']}" if len(cur) <= 2 else f"{cur} {product['price']}"


def make_image(product: dict, copy: dict, brand: dict, out_path: Path,
               local_images: list[str] | None = None) -> Path:
    W, H = 1080, 1350
    bg, accent, fg = _hex(brand["background"]), _hex(brand["accent"]), _hex(brand["text"])
    img = Image.new("RGB", (W, H), bg)
    photos = _load_images(product.get("images", [])[:1], local_images)
    top = 300
    if photos:
        img.paste(_fit_photo(photos[0], (W, 820), bg), (0, top))
    else:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([90, top + 60, W - 90, top + 760], radius=40, outline=accent, width=6)
        _draw_text_block(img, (product.get("title") or "")[:90], top + 300, 52, fg, W - 260)
    # headline area
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill=accent)
    _draw_text_block(img, copy["hook"], 60, 72, fg, W - 120, max_lines=2)
    _draw_text_block(img, copy.get("subhook", ""), 225, 36, accent, W - 160, max_lines=1)
    # footer
    price = _price_str(product)
    if price:
        _price_badge(img, price, accent, top + 820 + 30)
    foot = _font(32)
    handle = brand.get("handle", "")
    d.text(((W - d.textlength(handle, font=foot)) / 2, H - 70), handle, font=foot, fill=(170, 170, 170))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "JPEG", quality=90)
    return out_path


def _slide(photo: Image.Image | None, title: str, sub: str, brand: dict, price: str | None) -> Image.Image:
    W, H = 1080, 1920
    bg, accent, fg = _hex(brand["background"]), _hex(brand["accent"]), _hex(brand["text"])
    if photo is not None:
        img = _blur_bg(photo, (W, H), bg)
        # keep the product in the top ~60% so the text never covers it
        fg_img = ImageOps.contain(photo, (int(W * 0.84), int(H * 0.52)))
        img.paste(fg_img, ((W - fg_img.width) // 2, 140 + (int(H * 0.52) - fg_img.height) // 2))
    else:
        img = Image.new("RGB", (W, H), bg)
    # dark gradient bottom for text
    grad = Image.new("L", (1, H))
    for y in range(H):
        grad.putpixel((0, y), int(max(0, (y - H * 0.45) / (H * 0.55)) * 230))
    shade = Image.new("RGB", (W, H), (0, 0, 0))
    img = Image.composite(shade, img, grad.resize((W, H)))
    y = _draw_text_block(img, title, int(H * 0.66), 84, fg, W - 140, max_lines=3)
    if sub:
        y = _draw_text_block(img, sub, y + 20, 46, accent, W - 160, max_lines=2)
    if price:
        _price_badge(img, price, accent, y + 30)
    d = ImageDraw.Draw(img)
    foot = _font(34)
    handle = brand.get("handle", "")
    d.text(((W - d.textlength(handle, font=foot)) / 2, H - 110), handle, font=foot, fill=(200, 200, 200))
    return img


def make_video(product: dict, copy: dict, brand: dict, out_path: Path,
               local_images: list[str] | None = None, seconds_per_slide: float = 2.6) -> Path:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed; use media_type image or install ffmpeg")
    photos = _load_images(product.get("images", [])[:4], local_images)
    price = _price_str(product)
    bullets = (copy.get("bullets") or [])[:3]
    slides_spec = [(copy["hook"], copy.get("subhook", ""), None)]
    slides_spec += [(b, "", None) for b in bullets]
    slides_spec.append(((product.get("title") or "")[:70], "Link in the replies ↓", price))

    fps = 30
    frames = int(seconds_per_slide * fps)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts = []
        for i, (title, sub, pr) in enumerate(slides_spec):
            photo = photos[i % len(photos)] if photos else None
            png = tmp / f"s{i}.png"
            # render slightly larger so the zoom has room
            _slide(photo, title, sub, brand, pr).save(png)
            clip = tmp / f"s{i}.mp4"
            zoom = f"zoompan=z='min(zoom+0.0009,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps={fps}"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png),
                 "-vf", f"scale=1188:2112,{zoom},format=yuv420p",
                 "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast",
                 "-crf", "21", str(clip)], check=True)
            parts.append(clip)
        listing = tmp / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
             "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
             "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart", str(out_path)], check=True)
    return out_path

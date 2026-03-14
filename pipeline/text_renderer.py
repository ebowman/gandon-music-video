"""PIL-based text rendering for title cards, lower thirds, and subtitles."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from pipeline.config_loader import StyleConfig


CACHE_DIR = "cache/title_cards"


def _ensure_cache_dir(config_dir: str) -> Path:
    cache = Path(config_dir) / CACHE_DIR
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert '#RRGGBB' to (R, G, B) tuple."""
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))


def _load_font(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    """Load a font, falling back to default if path is empty or missing."""
    if font_path and Path(font_path).exists():
        return ImageFont.truetype(font_path, size)
    return ImageFont.load_default()


def render_title_card(
    section_number: str,
    label: str,
    resolution: tuple[int, int],
    style: StyleConfig,
    config_dir: str,
) -> str:
    """Render a section title card as a PNG image. Returns path to image."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)

    # Cache key
    key = hashlib.sha256(
        f"{section_number}:{label}:{w}x{h}".encode()
    ).hexdigest()[:12]
    cache_path = cache_dir / f"title-{key}.png"

    if cache_path.exists():
        return str(cache_path)

    bg_color = _hex_to_rgb(style.background_color)
    text_color = _hex_to_rgb(style.text_color)
    accent_color = _hex_to_rgb(style.accent_color)

    img = Image.new("RGB", (w, h), bg_color)
    draw = ImageDraw.Draw(img)

    # Section number — small uppercase
    font_number = _load_font(style.font_body, 24)
    number_text = section_number.upper() if section_number else ""

    # Section label — large heading font
    font_label = _load_font(style.font_heading, 48)

    # Calculate vertical center
    center_y = h // 2

    if number_text:
        # Draw section number above center
        bbox_num = draw.textbbox((0, 0), number_text, font=font_number)
        num_w = bbox_num[2] - bbox_num[0]
        num_h = bbox_num[3] - bbox_num[1]
        draw.text(
            ((w - num_w) // 2, center_y - 60),
            number_text,
            fill=text_color,
            font=font_number,
        )

    # Draw label
    bbox_label = draw.textbbox((0, 0), label, font=font_label)
    label_w = bbox_label[2] - bbox_label[0]
    draw.text(
        ((w - label_w) // 2, center_y - 15),
        label,
        fill=text_color,
        font=font_label,
    )

    # Horizontal rule (accent color)
    rule_y = center_y + 50
    rule_w = min(label_w + 40, w - 200)
    rule_x = (w - rule_w) // 2
    draw.rectangle(
        [rule_x, rule_y, rule_x + rule_w, rule_y + 2],
        fill=accent_color,
    )

    img.save(str(cache_path), "PNG")
    return str(cache_path)


def render_section2_title_card(
    section_number: str,
    label: str,
    track_listing: list[str],
    resolution: tuple[int, int],
    style: StyleConfig,
    config_dir: str,
) -> str:
    """Render Section 2 title card with track listing. Returns path to image."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)

    tracks_str = "|".join(track_listing)
    key = hashlib.sha256(
        f"{section_number}:{label}:{tracks_str}:{w}x{h}".encode()
    ).hexdigest()[:12]
    cache_path = cache_dir / f"title-s2-{key}.png"

    if cache_path.exists():
        return str(cache_path)

    bg_color = _hex_to_rgb(style.background_color)
    text_color = _hex_to_rgb(style.text_color)
    accent_color = _hex_to_rgb(style.accent_color)

    img = Image.new("RGB", (w, h), bg_color)
    draw = ImageDraw.Draw(img)

    font_number = _load_font(style.font_body, 24)
    font_label = _load_font(style.font_heading, 44)
    font_track = _load_font(style.font_body, 20)

    # Layout: number, label, rule, track listing
    y = h // 2 - 80

    # Section number
    number_text = section_number.upper() if section_number else ""
    if number_text:
        bbox = draw.textbbox((0, 0), number_text, font=font_number)
        nw = bbox[2] - bbox[0]
        draw.text(((w - nw) // 2, y), number_text, fill=text_color, font=font_number)
        y += 35

    # Label
    bbox = draw.textbbox((0, 0), label, font=font_label)
    lw = bbox[2] - bbox[0]
    draw.text(((w - lw) // 2, y), label, fill=text_color, font=font_label)
    y += 55

    # Rule
    rule_w = min(lw + 40, w - 200)
    rule_x = (w - rule_w) // 2
    draw.rectangle([rule_x, y, rule_x + rule_w, y + 2], fill=accent_color)
    y += 25

    # Track listing
    for track in track_listing:
        bbox = draw.textbbox((0, 0), track, font=font_track)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) // 2, y), track, fill=text_color, font=font_track)
        y += 28

    img.save(str(cache_path), "PNG")
    return str(cache_path)


def render_lower_third(
    text: str,
    resolution: tuple[int, int],
    style: StyleConfig,
    config_dir: str,
) -> str:
    """Render a lower-third overlay as a PNG with transparency. Returns path."""
    w, h = resolution
    cache_dir = _ensure_cache_dir(config_dir)

    key = hashlib.sha256(f"lt:{text}:{w}x{h}".encode()).hexdigest()[:12]
    cache_path = cache_dir / f"lt-{key}.png"

    if cache_path.exists():
        return str(cache_path)

    # RGBA for transparency
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    text_color = _hex_to_rgb(style.text_color)
    font = _load_font(style.font_body, 18)

    # Background bar
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    bar_padding = 12
    bar_x = 40
    bar_y = h - 80
    bar_w = text_w + bar_padding * 2
    bar_h = text_h + bar_padding * 2

    # Semi-transparent dark background
    bg_color = (13, 15, 18, int(0.85 * 255))
    draw.rectangle(
        [bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
        fill=bg_color,
    )

    # Text
    draw.text(
        (bar_x + bar_padding, bar_y + bar_padding),
        text,
        fill=(*text_color, 255),
        font=font,
    )

    img.save(str(cache_path), "PNG")
    return str(cache_path)

"""
Original Celestial SVG Chart Generators for YANDOW AI (ญาณดาว).

100% programmatically generated Cleanroom IP vector graphics:
  - Thai Zodiac Circular Wheel (ราศีเมษ at top, counter-clockwise 12 wedges)
  - Minimalist YANDOW AI Celestial Star Emblem
"""

from __future__ import annotations

import math
from typing import Any

THAI_SIGN_SHORT: list[str] = [
    "เมษ", "พฤษภ", "เมถุน", "กรกฎ",
    "สิงห์", "กันย์", "ตุลย์", "พิจิก",
    "ธนู", "มังกร", "กุมภ์", "มีน",
]

PLANET_THAI_NUMERAL: dict[int, str] = {
    1: "๑",
    2: "๒",
    3: "๓",
    4: "๔",
    5: "๕",
    6: "๖",
    7: "๗",
    8: "๘",
    9: "๙",
    0: "๐",
}


def render_brand_emblem_svg(size: int = 44, color: str = "#D4AF37") -> str:
    """Minimalist 8-point celestial star emblem for YANDOW AI (ญาณดาว)."""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 64 64" '
        f'xmlns="http://www.w3.org/2000/svg" aria-label="YANDOW AI Emblem">'
        f'<circle cx="32" cy="32" r="29" fill="none" stroke="{color}" stroke-width="1.5" opacity="0.65"/>'
        f'<circle cx="32" cy="32" r="24" fill="none" stroke="{color}" stroke-width="0.8" stroke-dasharray="2 3" opacity="0.5"/>'
        f'<path d="M32 7 L35.5 27.5 L57 32 L35.5 36.5 L32 57 L28.5 36.5 L7 32 L28.5 27.5 Z" '
        f'fill="{color}" opacity="0.95"/>'
        f'<path d="M32 18 L34 30 L46 32 L34 34 L32 46 L30 34 L18 32 L30 30 Z" '
        f'fill="#FFFFFF" opacity="0.35"/>'
        f'<circle cx="32" cy="32" r="3.2" fill="#0F172A" stroke="{color}" stroke-width="1.5"/>'
        f"</svg>"
    )


def _polar_to_xy(cx: float, cy: float, r: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def render_thai_zodiac_wheel_svg(
    thai_zodiac_natal: dict[str, Any],
    theme: str = "dark",
    size: int = 380,
) -> str:
    """
    Generate an original Thai Sidereal Zodiac Circular Chart SVG.
    - Sign 0 (เมษ) sits centered at 12 o'clock (-90° in SVG coords).
    - Progresses counter-clockwise by 30° per sign (traditional Thai chart layout).
    - Safely lays out multiple planets in a single sign without overlap.
    """
    if theme == "light":
        bg_ring = "#FAF7F0"
        inner_fill = "#FFFFFF"
        border_gold = "#B58D3D"
        spoke_color = "#D6C6A5"
        sign_text_color = "#1E293B"
        planet_text_color = "#0F172A"
        lagna_bg = "#1E293B"
        lagna_text = "#F6E3B4"
        center_title = "#0F172A"
        center_sub = "#7C5E22"
        highlight_wedge = "#F3E8CE"
    else:
        bg_ring = "#131C31"
        inner_fill = "#0B1120"
        border_gold = "#D4AF37"
        spoke_color = "#334155"
        sign_text_color = "#CBD5E1"
        planet_text_color = "#F8FAFC"
        lagna_bg = "#D4AF37"
        lagna_text = "#0F172A"
        center_title = "#F5E1A4"
        center_sub = "#94A3B8"
        highlight_wedge = "#1E293B"

    cx = cy = 200.0
    r_outer = 188.0
    r_sign_band = 154.0
    r_inner = 68.0

    # Group tokens by sign_index (0..11)
    sign_tokens: dict[int, list[tuple[str, bool]]] = {i: [] for i in range(12)}
    lagna_idx = None
    if thai_zodiac_natal.get("lagna_available") and thai_zodiac_natal.get("lagna"):
        lagna_idx = int(thai_zodiac_natal["lagna"]["sign_index"])
        sign_tokens[lagna_idx].append(("ลั", True))

    for p in thai_zodiac_natal.get("planets", []):
        s_idx = int(p["sign_index"])
        glyph = PLANET_THAI_NUMERAL.get(int(p["planet_num"]), str(p["planet_num"]))
        sign_tokens[s_idx].append((glyph, False))

    svg_parts: list[str] = [
        f'<svg width="{size}" height="{size}" viewBox="0 0 400 400" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="ผังจักราศีลาหิรี ญาณดาว">',
        # Outer & base circles
        f'<circle cx="{cx}" cy="{cy}" r="{r_outer + 4}" fill="none" stroke="{border_gold}" stroke-width="1" opacity="0.45"/>',
        f'<circle cx="{cx}" cy="{cy}" r="{r_outer}" fill="{bg_ring}" stroke="{border_gold}" stroke-width="2"/>',
    ]

    # Highlight Lagna wedge if available
    if lagna_idx is not None:
        center_angle = -90.0 - lagna_idx * 30.0
        a1 = center_angle + 15.0
        a2 = center_angle - 15.0
        x1, y1 = _polar_to_xy(cx, cy, r_sign_band, a1)
        x2, y2 = _polar_to_xy(cx, cy, r_sign_band, a2)
        x3, y3 = _polar_to_xy(cx, cy, r_inner, a2)
        x4, y4 = _polar_to_xy(cx, cy, r_inner, a1)
        svg_parts.append(
            f'<path d="M {x1:.1f} {y1:.1f} A {r_sign_band} {r_sign_band} 0 0 0 {x2:.1f} {y2:.1f} '
            f'L {x3:.1f} {y3:.1f} A {r_inner} {r_inner} 0 0 1 {x4:.1f} {y4:.1f} Z" '
            f'fill="{highlight_wedge}" opacity="0.85"/>'
        )

    # Ring dividers
    svg_parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_sign_band}" fill="none" stroke="{border_gold}" stroke-width="1.2" opacity="0.75"/>'
    )

    # 12 radial spokes & sign labels & planet tokens
    for i in range(12):
        # Wedge i centered at (-90 - 30*i) degrees; boundary at (-90 - 30*i + 15)
        boundary_angle = -90.0 - i * 30.0 + 15.0
        bx1, by1 = _polar_to_xy(cx, cy, r_inner, boundary_angle)
        bx2, by2 = _polar_to_xy(cx, cy, r_outer, boundary_angle)
        svg_parts.append(
            f'<line x1="{bx1:.1f}" y1="{by1:.1f}" x2="{bx2:.1f}" y2="{by2:.1f}" '
            f'stroke="{spoke_color}" stroke-width="1"/>'
        )

        # Sign label in outer band
        mid_angle = -90.0 - i * 30.0
        sx, sy = _polar_to_xy(cx, cy, (r_outer + r_sign_band) / 2.0, mid_angle)
        svg_parts.append(
            f'<text x="{sx:.1f}" y="{sy:.1f}" fill="{sign_text_color}" '
            f'font-size="11.5" font-weight="600" text-anchor="middle" '
            f'dominant-baseline="central">{THAI_SIGN_SHORT[i]}</text>'
        )

        # Planets & Lagna tokens inside wedge i
        tokens = sign_tokens[i]
        if not tokens:
            continue

        # Split into up to 2 concentric rows (outer row up to 3, inner row remainder)
        if len(tokens) <= 2:
            rows = [(112.0, tokens)]
        elif len(tokens) <= 4:
            rows = [(124.0, tokens[:2]), (94.0, tokens[2:])]
        else:
            rows = [(128.0, tokens[:3]), (96.0, tokens[3:])]

        for radius_row, row_tokens in rows:
            n = len(row_tokens)
            # Angular spread inside the 30-degree wedge
            spread = 9.0 if radius_row > 110 else 11.5
            for idx_t, (glyph, is_lagna) in enumerate(row_tokens):
                offset_deg = (idx_t - (n - 1) / 2.0) * spread
                tx, ty = _polar_to_xy(cx, cy, radius_row, mid_angle + offset_deg)
                if is_lagna:
                    svg_parts.append(
                        f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="11" fill="{lagna_bg}"/>'
                    )
                    svg_parts.append(
                        f'<text x="{tx:.1f}" y="{ty:.1f}" fill="{lagna_text}" '
                        f'font-size="11" font-weight="700" text-anchor="middle" '
                        f'dominant-baseline="central">{glyph}</text>'
                    )
                else:
                    svg_parts.append(
                        f'<text x="{tx:.1f}" y="{ty:.1f}" fill="{planet_text_color}" '
                        f'font-size="14" font-weight="700" text-anchor="middle" '
                        f'dominant-baseline="central">{glyph}</text>'
                    )

    # Inner center medallion
    svg_parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_inner}" fill="{inner_fill}" stroke="{border_gold}" stroke-width="1.6"/>'
    )
    svg_parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_inner - 5}" fill="none" stroke="{border_gold}" stroke-width="0.6" stroke-dasharray="2 3" opacity="0.55"/>'
    )

    center_line_2 = (
        f"ลัคนา {thai_zodiac_natal['lagna']['sign_th']}"
        if lagna_idx is not None
        else "จักราศีลาหิรี"
    )
    center_line_3 = f"อาทิตย์ {thai_zodiac_natal['sun_sign_th']} • จันทร์ {thai_zodiac_natal['moon_sign_th']}"

    svg_parts.append(
        f'<text x="{cx}" y="{cy - 18}" fill="{center_title}" font-size="15" font-weight="700" '
        f'text-anchor="middle" dominant-baseline="central">ญาณดาว</text>'
    )
    svg_parts.append(
        f'<text x="{cx}" y="{cy + 3}" fill="{center_sub}" font-size="11.5" font-weight="600" '
        f'text-anchor="middle" dominant-baseline="central">{center_line_2}</text>'
    )
    svg_parts.append(
        f'<text x="{cx}" y="{cy + 21}" fill="{sign_text_color}" font-size="9.5" '
        f'text-anchor="middle" dominant-baseline="central">{center_line_3}</text>'
    )
    svg_parts.append("</svg>")
    return "".join(svg_parts)

"""
Card & Deep Report Rendering Service for YANDOW AI (ญาณดาว).

Combines 3-Astrology Engine outputs + Original SVG Graphics + Jinja2 Templates
to produce:
  1. Free Hook Shareable Card (1080x1350 PNG)
  2. Deep Report Editorial Almanac (A4 Multi-page PDF — 199฿)
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from yandow.engine.seven_numbers import (
    BASE_4_POWER_LABELS,
    STRONG_BASE_4_POWERS,
)
from yandow.renderer.exporter import html_to_pdf, html_to_png
from yandow.renderer.svg_charts import (
    render_brand_emblem_svg,
    render_thai_zodiac_wheel_svg,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

THAI_MONTHS = [
    "", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
]

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def format_thai_be_date(iso_date: str) -> str:
    d = datetime.date.fromisoformat(iso_date)
    return f"{d.day} {THAI_MONTHS[d.month]} {d.year + 543}"


def _short_power_label(val: int) -> str:
    label = BASE_4_POWER_LABELS.get(val, "")
    return label.replace("กำลังพระ", "").replace("กำลัง", "")


def _build_seven_rows(seven_natal: dict[str, Any], compact: bool) -> list[dict[str, Any]]:
    bases = seven_natal["bases"]
    houses = seven_natal["house_labels"]

    def _row(label: str, base_key: str, house_key: str | None = None, is_b4: bool = False):
        vals = bases[base_key]
        h_list = houses[house_key] if house_key else [""] * 7
        cells = []
        for idx, v in enumerate(vals):
            if is_b4:
                cells.append(
                    {
                        "val": v,
                        "sub": _short_power_label(v),
                        "is_strong": v in STRONG_BASE_4_POWERS,
                    }
                )
            else:
                cells.append({"val": v, "sub": h_list[idx], "is_strong": False})
        return {"label": label, "is_base_4": is_b4, "cells": cells}

    if compact:
        return [
            _row("ฐาน 1 (วัน)", "base_1", "base_1"),
            _row("ฐาน 2 (เดือน)", "base_2", "base_2"),
            _row("ฐาน 3 (ปี)", "base_3", "base_3"),
            _row("ฐาน 4 (กำลัง)", "base_4", None, is_b4=True),
            _row("ฐาน 8 (จรปัจจุบัน)", "base_8", "base_8"),
            _row("ฐาน 9 (ผลลัพธ์)", "base_9", "base_9"),
        ]

    return [
        _row("ฐาน 1 (วัน)", "base_1", "base_1"),
        _row("ฐาน 2 (เดือน)", "base_2", "base_2"),
        _row("ฐาน 3 (ปี)", "base_3", "base_3"),
        _row("ฐาน 4 (ผลรวม)", "base_4", None, is_b4=True),
        _row("ฐาน 5", "base_5", None),
        _row("ฐาน 6", "base_6", None),
        _row("ฐาน 7", "base_7", None),
        _row("ฐาน 8 (ปัจจุบัน)", "base_8", "base_8"),
        _row("ฐาน 9 (ผลลัพธ์)", "base_9", "base_9"),
    ]


def _common_template_vars(full_context: dict[str, Any], theme: str, wheel_size: int) -> dict[str, Any]:
    natal = full_context["natal"]
    transits = full_context["transits"]
    sn_natal = natal["seven_numbers"]
    strong_cols = sn_natal["highlights"]["strong_base_4_columns"]
    strong_summary = (
        ", ".join(f"{c['label']} ({c['value']})" for c in strong_cols[:2])
        if strong_cols
        else "สมดุลทุกฐาน"
    )

    return {
        "profile_label": full_context["profile_label"],
        "birth_input": natal["birth_input"],
        "birth_resolution": natal["astrological_date_resolution"],
        "birth_date_th": format_thai_be_date(natal["birth_input"]["civil_date"]),
        "target_date_th": format_thai_be_date(full_context["target_date"]),
        "age_yang": transits["seven_numbers"]["age_yang"],
        "active_col_7": transits["seven_numbers"]["cycle_7_column"],
        "seven_numbers": sn_natal,
        "strong_b4_summary": strong_summary,
        "phrom_natal": natal["phrommachat"],
        "phrom_transit": transits["phrommachat"],
        "thai_zodiac": natal["thai_zodiac"],
        "convergence": full_context["convergence_signals"],
        "emblem_svg": render_brand_emblem_svg(size=52 if theme == "dark" else 44),
        "zodiac_wheel_svg": render_thai_zodiac_wheel_svg(
            natal["thai_zodiac"], theme=theme, size=wheel_size
        ),
    }


def render_free_hook_card_html(full_context: dict[str, Any]) -> str:
    """Render HTML for the 1080x1350 Free Hook Shareable Celestial Card."""
    tpl = _jinja_env.get_template("free_card.html")
    ctx = _common_template_vars(full_context, theme="dark", wheel_size=346)
    ctx["compact_seven_rows"] = _build_seven_rows(
        full_context["natal"]["seven_numbers"], compact=True
    )
    return tpl.render(**ctx)


def export_free_hook_card_png(full_context: dict[str, Any], output_path: Path) -> Path:
    """Render and export the 1080x1350 Free Hook Card directly to PNG."""
    html_str = render_free_hook_card_html(full_context)
    return html_to_png(html_str, output_path, width=1080, height=1350)


def render_deep_report_html(
    full_context: dict[str, Any],
    report_content: dict[str, Any],
) -> str:
    """Render HTML for the A4 Multi-Page Deep Report (199฿)."""
    tpl = _jinja_env.get_template("deep_report.html")
    ctx = _common_template_vars(full_context, theme="light", wheel_size=224)
    ctx["full_seven_rows"] = _build_seven_rows(
        full_context["natal"]["seven_numbers"], compact=False
    )
    ctx["report_content"] = report_content
    return tpl.render(**ctx)


def export_deep_report_pdf(
    full_context: dict[str, Any],
    report_content: dict[str, Any],
    output_path: Path,
) -> Path:
    """Render and export the A4 Deep Report (199฿) directly to PDF."""
    html_str = render_deep_report_html(full_context, report_content)
    return html_to_pdf(html_str, output_path)

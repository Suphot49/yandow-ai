"""
Selective Cleanroom Knowledge Base Loader for YANDOW AI (ญาณดาว).

Extracts ONLY the KB entries actually referenced by a client's 3-system chart
so LLM prompts stay concise, accurate, and low-cost in tokens.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

KB_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def _load_json(filename: str) -> dict[str, Any]:
    path = KB_DIR / filename
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def get_seven_numbers_kb() -> dict[str, Any]:
    return _load_json("seven_numbers_kb.json")


def get_phrommachat_kb() -> dict[str, Any]:
    return _load_json("phrommachat_kb.json")


def get_zodiac_kb() -> dict[str, Any]:
    return _load_json("zodiac_kb.json")


def extract_relevant_kb(
    full_context: dict[str, Any],
    service_type: str = "quick_29",
) -> dict[str, Any]:
    """
    Retrieve a compact, chart-specific subset of the Cleanroom Knowledge Base
    tailored to the client's active planets, houses, Phrommachat station,
    Maha Taksa, Sawoei Ayu, and Thai Zodiac positions.
    """
    sn_kb = get_seven_numbers_kb()
    ph_kb = get_phrommachat_kb()
    zd_kb = get_zodiac_kb()

    natal = full_context["natal"]
    transits = full_context["transits"]

    # 1. Seven Numbers relevant subset
    sn_natal = natal["seven_numbers"]
    sn_transit = transits["seven_numbers"]

    key_planets = {str(p) for p in sn_natal["code"]}
    key_planets.add(str(sn_transit["cycle_21_active"]["planet"]))
    for link in sn_natal["highlights"]["stressed_links"][:3]:
        key_planets.add(str(link["planet_num"]))

    key_houses = {
        sn_transit["cycle_21_active"]["house"],
        sn_transit["cycle_7_active"]["base_1"]["house"],
        sn_transit["cycle_7_active"]["base_2"]["house"],
        sn_transit["cycle_7_active"]["base_3"]["house"],
        sn_transit["cycle_7_active"]["base_8"]["house"],
        sn_transit["cycle_7_active"]["base_9"]["house"],
    }
    key_b4 = {str(sn_transit["cycle_7_active"]["base_4_power"]["value"])}
    for col in sn_natal["highlights"]["strong_base_4_columns"]:
        key_b4.add(str(col["value"]))

    sn_subset = {
        "planets": {k: sn_kb["planets"][k] for k in sorted(key_planets) if k in sn_kb["planets"]},
        "houses": {h: sn_kb["houses"][h] for h in sorted(key_houses) if h in sn_kb["houses"]},
        "base_4_powers": {k: sn_kb["base_4_powers"][k] for k in sorted(key_b4) if k in sn_kb["base_4_powers"]},
    }

    # 2. Phrommachat & Taksa relevant subset
    ph_natal = natal["phrommachat"]
    ph_transit = transits["phrommachat"]
    station_name = ph_transit["phrommachat_station"]["name"]
    element_name = ph_natal["zodiac"]["element"]
    major_p = str(ph_transit["sawoei_ayu"]["major_planet_num"])
    sub_p = str(ph_transit["sawoei_ayu"]["sub_planet_num"])

    ph_subset = {
        "active_station": {
            station_name: ph_kb["stations"].get(station_name, {}),
        },
        "zodiac_element": {
            element_name: ph_kb["zodiac_elements"].get(element_name, ""),
        },
        "sawoei_ayu_themes": {
            k: ph_kb["sawoei_ayu_themes"][k]
            for k in sorted({major_p, sub_p})
            if k in ph_kb["sawoei_ayu_themes"]
        },
        "taksa_roles": ph_kb["taksa_roles"] if service_type in ("deep_49", "report_199", "good_day_29") else {
            k: ph_kb["taksa_roles"][k] for k in ("เดช", "ศรี", "มนตรี", "กาลกิณี")
        },
    }

    # 3. Thai Zodiac relevant subset
    zd_natal = natal["thai_zodiac"]
    relevant_signs = {zd_natal["sun_sign_th"], zd_natal["moon_sign_th"]}
    if zd_natal.get("lagna"):
        relevant_signs.add(zd_natal["lagna"]["sign_th"])

    relevant_dignities = {
        d
        for item in zd_natal.get("dignity_highlights", [])
        for d in item.get("dignities", [])
    }

    zd_subset: dict[str, Any] = {
        "signs": {s: zd_kb["signs"][s] for s in sorted(relevant_signs) if s in zd_kb["signs"]},
        "dignities": {d: zd_kb["dignities"][d] for d in sorted(relevant_dignities) if d in zd_kb["dignities"]},
        "major_transits": zd_kb["major_transits"],
    }

    if service_type == "dream_29":
        zd_subset["dream_framework"] = zd_kb["dream_framework"]

    return {
        "seven_numbers_kb": sn_subset,
        "phrommachat_kb": ph_subset,
        "zodiac_kb": zd_subset,
    }

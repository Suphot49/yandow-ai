"""
Engine 1: Thai Seven Numbers 9-Base (เลข 7 ตัว 9 ฐาน) + Kalayok (กาลโยค)
for YANDOW AI (ญาณดาว).

Pure mathematical implementation of traditional public-domain Thai astrology
calculation methods (Cleanroom IP — no copyrighted prose or tables).
"""

from __future__ import annotations

import datetime
from typing import Any, Optional

from yandow.engine.calendar_loader import (
    CalendarDay,
    CalendarLookup,
    ResolvedAstrologicalDate,
    get_calendar_lookup,
)

# Traditional planet names for numbers 1..7
PLANET_NAMES_TH: dict[int, str] = {
    1: "อาทิตย์",
    2: "จันทร์",
    3: "อังคาร",
    4: "พุธ",
    5: "พฤหัสบดี",
    6: "ศุกร์",
    7: "เสาร์",
}

WEEKDAY_NUM_TO_TH: dict[int, str] = {
    1: "วันอาทิตย์",
    2: "วันจันทร์",
    3: "วันอังคาร",
    4: "วันพุธ",
    5: "วันพฤหัสบดี",
    6: "วันศุกร์",
    7: "วันเสาร์",
}

# Day Yam cycle (ยามกลางวัน): 1 -> 6 -> 4 -> 2 -> 7 -> 5 -> 3
DAY_YAM_CYCLE: list[int] = [1, 6, 4, 2, 7, 5, 3]

# 35 traditional houses across Bases 1, 2, 3, 8, 9
BASE_1_HOUSES: list[str] = [
    "อัตตะ", "หินะ", "ธนัง", "ปิตา", "มาตา", "โภคา", "มัชฌิมา"
]
BASE_2_HOUSES: list[str] = [
    "ตนุ", "กดุมภะ", "สหัชชะ", "พันธุ", "ปุตตะ", "อริ", "ปัตตานิ"
]
BASE_3_HOUSES: list[str] = [
    "มรณะ", "สุภะ", "กัมมะ", "ลาภะ", "พยายะ", "ทาสา", "ทาสี"
]
BASE_8_HOUSES: list[str] = [
    "อาตมะ", "ทาสา", "สิทธิโชค", "โภคสมบัติ", "มหาโจร", "มหาอุบาทว์", "มหาอุปถัมภ์"
]
BASE_9_HOUSES: list[str] = [
    "อัตตะ", "สักกะ", "ญาติ", "ธนัง", "เคหัง", "นาวัง", "ภริยัง"
]

# Base 4 planetary powers (3..21) — traditional astrological designations
BASE_4_POWER_LABELS: dict[int, str] = {
    3: "กำลังอังคารเล็ก",
    4: "กำลังพุธเล็ก",
    5: "กำลังพฤหัสบดีเล็ก",
    6: "กำลังอาทิตย์",
    7: "กำลังเสาร์เล็ก",
    8: "กำลังอังคาร",
    9: "กำลังพระเกตุ",
    10: "กำลังเสาร์",
    11: "ราชาโชค",
    12: "กำลังพระราหู",
    13: "มหาอุจจ์",
    14: "จักรพรรดิ",
    15: "กำลังจันทร์",
    16: "โสฬสมงคล",
    17: "กำลังพุธ",
    18: "มหาจักรพรรดิ",
    19: "กำลังพฤหัสบดี",
    20: "กำลังเสาร์ใหญ่",
    21: "กำลังศุกร์",
}

STRONG_BASE_4_POWERS: set[int] = {11, 13, 14, 16, 18, 19, 21}

CHALLENGED_HOUSES: set[str] = {
    "หินะ", "อริ", "มรณะ", "พยายะ", "มหาโจร", "มหาอุบาทว์"
}
AUSPICIOUS_HOUSES: set[str] = {
    "ธนัง", "โภคา", "กดุมภะ", "สุภะ", "กัมมะ", "ลาภะ",
    "สิทธิโชค", "โภคสมบัติ", "มหาอุปถัมภ์"
}
CORE_IDENTITY_HOUSES: set[str] = {
    "อัตตะ", "ตนุ", "อาตมะ", "ธนัง", "กดุมภะ", "กัมมะ", "ปัตตานิ", "ภริยัง"
}

# Classical Thai planetary pair relationships (1..7; 8 is Rahu in base 4 = 12)
PLANETARY_PAIRS: dict[str, list[tuple[int, int]]] = {
    "คู่มิตร": [(1, 5), (2, 4), (3, 6)],
    "คู่ธาตุ": [(1, 7), (2, 5), (4, 6)],
    "คู่สมพล": [(1, 6), (3, 5), (4, 7)],
    "คู่ศัตรู": [(1, 3), (2, 5), (6, 7)],
}

# Auspicious Thai lunar days (ดิถีดีตามหลักโบราณ)
AUSPICIOUS_LUNAR_DAYS: set[tuple[str, int]] = {
    ("ขึ้น", 6), ("ขึ้น", 10), ("ขึ้น", 13),
    ("แรม", 4), ("แรม", 7), ("แรม", 14),
}
CAUTION_LUNAR_DAYS: set[tuple[str, int]] = {
    ("ขึ้น", 1), ("ขึ้น", 4), ("ขึ้น", 8), ("ขึ้น", 11), ("ขึ้น", 14),
    ("แรม", 1), ("แรม", 5), ("แรม", 8), ("แรม", 12), ("แรม", 15),
}


def _mod1(value: int, modulus: int) -> int:
    """1-based modulo returning values in 1..modulus."""
    return ((value - 1) % modulus) + 1


def _cycle_from(start: int, length: int = 7) -> list[int]:
    return [_mod1(start + i, 7) for i in range(length)]


def _walk_day_yam(start: int, count: int = 7) -> list[int]:
    idx = DAY_YAM_CYCLE.index(start)
    return [DAY_YAM_CYCLE[(idx + i) % 7] for i in range(count)]


def compute_age_yang(
    birth_date: datetime.date, target_date: datetime.date
) -> tuple[int, int]:
    """
    Return (completed_age, age_yang).
    Thai อายุย่าง = completed_age + 1 (at least 1).
    """
    completed = target_date.year - birth_date.year
    if (target_date.month, target_date.day) < (birth_date.month, birth_date.day):
        completed -= 1
    completed = max(0, completed)
    return completed, completed + 1


def calculate_seven_numbers_natal(resolved: ResolvedAstrologicalDate) -> dict[str, Any]:
    """
    Calculate the full 9-base Seven Numbers chart (เลข 7 ตัว 9 ฐาน)
    from a resolved astrological date.
    """
    day: CalendarDay = resolved.astrological_day

    # 1. Code digits (รหัสดวง วัน-เดือน-ปี)
    day_code = day.weekday_num  # 1..7
    # เดือนแปดหลัง (88) uses effective month 8 -> (8-1)%7 + 1 = 1
    lunar_month_eff = 8 if day.lunar_month_num == 88 else day.lunar_month_num
    month_code = _mod1(lunar_month_eff, 7)
    year_code = _mod1(day.zodiac_year_num, 7)

    # 2. Bases 1..9
    base_1 = _cycle_from(day_code)
    base_2 = _cycle_from(month_code)
    base_3 = _cycle_from(year_code)
    base_4 = [base_1[i] + base_2[i] + base_3[i] for i in range(7)]
    base_5 = [_mod1(v, 7) for v in base_4]
    base_6 = [_mod1(2 * v, 7) for v in base_5]
    base_7 = [_mod1(2 * v, 7) for v in base_6]
    base_8 = _walk_day_yam(base_5[0])

    b9_last = _mod1(base_5[6] + base_8[6], 7)
    base_9 = list(reversed(_walk_day_yam(b9_last)))

    # 3. Map each planet (1..7) to all houses & base 4 powers it touches
    planet_positions: dict[int, dict[str, Any]] = {}
    base_house_pairs = [
        (1, base_1, BASE_1_HOUSES),
        (2, base_2, BASE_2_HOUSES),
        (3, base_3, BASE_3_HOUSES),
        (8, base_8, BASE_8_HOUSES),
        (9, base_9, BASE_9_HOUSES),
    ]

    for p in range(1, 8):
        houses: list[dict[str, Any]] = []
        base_4_powers: list[dict[str, Any]] = []
        seen_cols: set[int] = set()
        for base_num, row_vals, house_names in base_house_pairs:
            col = row_vals.index(p)
            h_name = house_names[col]
            houses.append(
                {
                    "base": base_num,
                    "column": col + 1,
                    "house": h_name,
                    "base_4_value": base_4[col],
                    "base_4_label": BASE_4_POWER_LABELS[base_4[col]],
                }
            )
            if base_num in (1, 2, 3) and col not in seen_cols:
                seen_cols.add(col)
                base_4_powers.append(
                    {
                        "column": col + 1,
                        "value": base_4[col],
                        "label": BASE_4_POWER_LABELS[base_4[col]],
                        "is_strong": base_4[col] in STRONG_BASE_4_POWERS,
                    }
                )

        house_set = {h["house"] for h in houses}
        challenged = sorted(house_set & CHALLENGED_HOUSES)
        auspicious = sorted(house_set & AUSPICIOUS_HOUSES)

        planet_positions[p] = {
            "planet_num": p,
            "planet_th": PLANET_NAMES_TH[p],
            "houses": houses,
            "base_4_powers": base_4_powers,
            "challenged_houses": challenged,
            "auspicious_houses": auspicious,
            "is_stressed": len(challenged) >= 2,
            "is_well_supported": len(auspicious) >= 2
            or any(bp["is_strong"] for bp in base_4_powers),
        }

    # 4. Identify notable structural columns & cross-connections (ชนเสีย / ชนดี)
    notable_columns: list[dict[str, Any]] = []
    for col in range(7):
        b4_val = base_4[col]
        col_planets = [base_1[col], base_2[col], base_3[col]]
        col_pairs: list[str] = []
        for pair_type, pair_list in PLANETARY_PAIRS.items():
            for a, b in pair_list:
                if a in col_planets and b in col_planets:
                    col_pairs.append(f"{pair_type} ({a}-{b})")
        notable_columns.append(
            {
                "column": col + 1,
                "houses": {
                    "base_1": BASE_1_HOUSES[col],
                    "base_2": BASE_2_HOUSES[col],
                    "base_3": BASE_3_HOUSES[col],
                    "base_8": BASE_8_HOUSES[col],
                    "base_9": BASE_9_HOUSES[col],
                },
                "planets": {
                    "base_1": base_1[col],
                    "base_2": base_2[col],
                    "base_3": base_3[col],
                    "base_4_sum": b4_val,
                    "base_4_label": BASE_4_POWER_LABELS[b4_val],
                    "base_5": base_5[col],
                    "base_6": base_6[col],
                    "base_7": base_7[col],
                    "base_8": base_8[col],
                    "base_9": base_9[col],
                },
                "is_strong_power": b4_val in STRONG_BASE_4_POWERS,
                "planetary_pairs_in_column": col_pairs,
            }
        )

    # Identify key stressed links (core house linked to challenged house via same planet)
    stressed_links: list[dict[str, Any]] = []
    auspicious_links: list[dict[str, Any]] = []
    for p, info in planet_positions.items():
        h_names = [h["house"] for h in info["houses"]]
        core_hits = [h for h in h_names if h in CORE_IDENTITY_HOUSES]
        if core_hits and info["challenged_houses"]:
            stressed_links.append(
                {
                    "planet_num": p,
                    "planet_th": PLANET_NAMES_TH[p],
                    "core_houses": core_hits,
                    "challenged_houses": info["challenged_houses"],
                }
            )
        if core_hits and info["auspicious_houses"]:
            auspicious_links.append(
                {
                    "planet_num": p,
                    "planet_th": PLANET_NAMES_TH[p],
                    "core_houses": core_hits,
                    "auspicious_houses": info["auspicious_houses"],
                }
            )

    return {
        "system": "เลข 7 ตัว 9 ฐาน",
        "code": [day_code, month_code, year_code],
        "code_display": f"{day_code}-{month_code}-{year_code}",
        "astrological_birth": {
            "weekday_num": day.weekday_num,
            "weekday_th": day.weekday_th,
            "lunar_day_th": day.lunar_day_th,
            "lunar_month_num": day.lunar_month_num,
            "lunar_month_th": day.lunar_month_th,
            "is_leap_month_88": day.lunar_month_num == 88,
            "zodiac_year_num": day.zodiac_year_num,
            "zodiac_year_th": day.zodiac_year_th,
            "is_before_sunrise": resolved.is_before_sunrise,
            "sunrise_utc7": resolved.civil_day.sunrise_utc7,
        },
        "bases": {
            "base_1": base_1,
            "base_2": base_2,
            "base_3": base_3,
            "base_4": base_4,
            "base_5": base_5,
            "base_6": base_6,
            "base_7": base_7,
            "base_8": base_8,
            "base_9": base_9,
        },
        "house_labels": {
            "base_1": BASE_1_HOUSES,
            "base_2": BASE_2_HOUSES,
            "base_3": BASE_3_HOUSES,
            "base_8": BASE_8_HOUSES,
            "base_9": BASE_9_HOUSES,
        },
        "columns": notable_columns,
        "planet_positions": {str(k): v for k, v in planet_positions.items()},
        "highlights": {
            "strong_base_4_columns": [
                {
                    "column": c["column"],
                    "value": c["planets"]["base_4_sum"],
                    "label": c["planets"]["base_4_label"],
                    "houses": [
                        c["houses"]["base_1"],
                        c["houses"]["base_2"],
                        c["houses"]["base_3"],
                    ],
                }
                for c in notable_columns
                if c["is_strong_power"]
            ],
            "stressed_links": stressed_links,
            "auspicious_links": auspicious_links,
        },
    }


def calculate_seven_numbers_transit(
    natal_chart: dict[str, Any],
    birth_date: datetime.date,
    target_date: datetime.date,
) -> dict[str, Any]:
    """
    Calculate annual transit activation in Seven Numbers 9-Base using Thai อายุย่าง.
    """
    completed_age, age_yang = compute_age_yang(birth_date, target_date)
    bases = natal_chart["bases"]

    # 7-column cycle (used across Bases 1, 2, 3, 8, 9)
    col_idx_7 = (age_yang - 1) % 7
    # 21-house progression across Base 1 (1..7), Base 2 (8..14), Base 3 (15..21)
    idx_21 = (age_yang - 1) % 21
    base_21_num = (idx_21 // 7) + 1
    col_21_idx = idx_21 % 7
    house_21_list = [BASE_1_HOUSES, BASE_2_HOUSES, BASE_3_HOUSES][base_21_num - 1]
    planet_21 = bases[f"base_{base_21_num}"][col_21_idx]
    house_21_name = house_21_list[col_21_idx]

    active_b4 = bases["base_4"][col_idx_7]

    return {
        "target_date": target_date.isoformat(),
        "completed_age": completed_age,
        "age_yang": age_yang,
        "cycle_7_column": col_idx_7 + 1,
        "cycle_7_active": {
            "base_1": {"house": BASE_1_HOUSES[col_idx_7], "planet": bases["base_1"][col_idx_7], "planet_th": PLANET_NAMES_TH[bases["base_1"][col_idx_7]]},
            "base_2": {"house": BASE_2_HOUSES[col_idx_7], "planet": bases["base_2"][col_idx_7], "planet_th": PLANET_NAMES_TH[bases["base_2"][col_idx_7]]},
            "base_3": {"house": BASE_3_HOUSES[col_idx_7], "planet": bases["base_3"][col_idx_7], "planet_th": PLANET_NAMES_TH[bases["base_3"][col_idx_7]]},
            "base_4_power": {"value": active_b4, "label": BASE_4_POWER_LABELS[active_b4], "is_strong": active_b4 in STRONG_BASE_4_POWERS},
            "base_8": {"house": BASE_8_HOUSES[col_idx_7], "planet": bases["base_8"][col_idx_7], "planet_th": PLANET_NAMES_TH[bases["base_8"][col_idx_7]]},
            "base_9": {"house": BASE_9_HOUSES[col_idx_7], "planet": bases["base_9"][col_idx_7], "planet_th": PLANET_NAMES_TH[bases["base_9"][col_idx_7]]},
        },
        "cycle_21_active": {
            "base": base_21_num,
            "column": col_21_idx + 1,
            "house": house_21_name,
            "planet": planet_21,
            "planet_th": PLANET_NAMES_TH[planet_21],
            "is_challenged": house_21_name in CHALLENGED_HOUSES,
            "is_auspicious": house_21_name in AUSPICIOUS_HOUSES,
        },
    }


def calculate_kalayok_for_date(target_date: datetime.date) -> dict[str, Any]:
    """
    Calculate Thai Kalayok (กาลโยค: วันธงชัย, วันอธิบดี, วันอุบาทว์, วันโลกาวินาศ)
    using Chula Sakarat (จุลศักราช), switching on Songkran Thaloengsok (April 16).
    """
    if (target_date.month, target_date.day) < (4, 16):
        chula_sakarat = target_date.year - 639
    else:
        chula_sakarat = target_date.year - 638

    thongchai = _mod1(chula_sakarat * 10 + 3, 7)
    athibodi_seed = _mod1(chula_sakarat, 498)
    athibodi = _mod1(athibodi_seed, 7)
    ubat = _mod1(chula_sakarat * 10 + 2, 7)
    lokawinat = _mod1(chula_sakarat + 1120, 7)

    return {
        "chula_sakarat": chula_sakarat,
        "thongchai_weekday": thongchai,
        "thongchai_th": WEEKDAY_NUM_TO_TH[thongchai],
        "athibodi_weekday": athibodi,
        "athibodi_th": WEEKDAY_NUM_TO_TH[athibodi],
        "ubat_weekday": ubat,
        "ubat_th": WEEKDAY_NUM_TO_TH[ubat],
        "lokawinat_weekday": lokawinat,
        "lokawinat_th": WEEKDAY_NUM_TO_TH[lokawinat],
        "thongchai_conflicts_lokawinat": thongchai == lokawinat,
    }


def evaluate_personal_good_days(
    birth_weekday_num: int,
    taksa_natal_roles: dict[int, str],
    start_date: datetime.date,
    num_days: int = 14,
    calendar: Optional[CalendarLookup] = None,
) -> list[dict[str, Any]]:
    """
    Evaluate personal convenient auspicious days (ฤกษ์สะดวก / วันดี-วันควรระวังส่วนบุคคล)
    over a range of dates using Kalayok + Thai Lunar Day (ดิถี) + Natal Taksa.
    Excludes major ceremonial/medical timing by design.
    """
    cal = calendar or get_calendar_lookup()
    results: list[dict[str, Any]] = []

    for offset in range(num_days):
        d = start_date + datetime.timedelta(days=offset)
        cal_day = cal.get_day(d)
        kalayok = calculate_kalayok_for_date(d)
        wd = cal_day.weekday_num

        score = 0
        positive_tags: list[str] = []
        caution_tags: list[str] = []

        # 1. Kalayok check
        is_lokawinat = wd == kalayok["lokawinat_weekday"]
        is_ubat = wd == kalayok["ubat_weekday"]
        if wd == kalayok["thongchai_weekday"]:
            if is_lokawinat:
                caution_tags.append("วันธงชัยซ้อนวันโลกาวินาศ (ควรเลี่ยงงานสำคัญ)")
                score -= 2
            else:
                positive_tags.append("วันธงชัย")
                score += 2
        if wd == kalayok["athibodi_weekday"]:
            positive_tags.append("วันอธิบดี")
            score += 2
        if is_ubat:
            caution_tags.append("วันอุบาทว์")
            score -= 2
        if is_lokawinat and wd != kalayok["thongchai_weekday"]:
            caution_tags.append("วันโลกาวินาศ")
            score -= 2

        # 2. Personal Taksa role for this weekday
        role = taksa_natal_roles.get(wd, "")
        if role in ("ศรี", "เดช", "มนตรี"):
            positive_tags.append(f"วัน{role}ประจำวันเกิด")
            score += 2
        elif role == "กาลกิณี":
            caution_tags.append("วันกาลกิณีประจำวันเกิด")
            score -= 3

        # 3. Thai lunar day (ดิถีไทย)
        lunar_key = (cal_day.lunar_phase, cal_day.lunar_day_num)
        if lunar_key in AUSPICIOUS_LUNAR_DAYS:
            positive_tags.append(f"ดิถีดี ({cal_day.lunar_day_th})")
            score += 1
        elif lunar_key in CAUTION_LUNAR_DAYS:
            caution_tags.append(f"ดิถีควรรอบคอบ ({cal_day.lunar_day_th})")
            score -= 1

        if score >= 3 and not caution_tags:
            rating = "ดีมาก"
        elif score >= 1 and "วันกาลกิณีประจำวันเกิด" not in caution_tags:
            rating = "ดี"
        elif score <= -2:
            rating = "ควรระวัง"
        else:
            rating = "ปานกลาง"

        results.append(
            {
                "date": d.isoformat(),
                "weekday_th": f"วัน{cal_day.weekday_th}",
                "lunar_th": f"{cal_day.lunar_day_th} {cal_day.lunar_month_th}",
                "taksa_role": role,
                "score": score,
                "rating": rating,
                "positive_tags": positive_tags,
                "caution_tags": caution_tags,
            }
        )

    return results

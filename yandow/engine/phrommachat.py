"""
Engine 2: Phrommachat (พรหมชาติ) + Maha Taksa (มหาทักษา) +
Phra Sawoei Ayu / Phra Saek (พระเสวยอายุ / พระแทรก) for YANDOW AI (ญาณดาว).

Pure mathematical implementation of traditional public-domain Thai astrology
calculation methods (Cleanroom IP — no copyrighted prose or tables).
"""

from __future__ import annotations

import datetime
from typing import Any, Optional

from yandow.engine.calendar_loader import CalendarDay, ResolvedAstrologicalDate
from yandow.engine.seven_numbers import compute_age_yang

# 12-station traditional Phrommachat wheel (clockwise from station 1)
PHROMMACHAT_STATIONS: list[dict[str, str]] = [
    {"id": 1, "name": "เจดีย์", "valence": "ดีมาก", "theme": "บุญวาสนา ความสงบ ความเจริญก้าวหน้า"},
    {"id": 2, "name": "ฉัตรเงิน", "valence": "ดี", "theme": "ทรัพย์สิน การเงิน โชคลาภจากผู้สนับสนุน"},
    {"id": 3, "name": "คอขาด", "valence": "ควรระวัง", "theme": "ความตึงเครียด อุปสรรคใหญ่ การเปลี่ยนแปลงกะทันหัน"},
    {"id": 4, "name": "เรือนหลวง", "valence": "ดี", "theme": "หน้าที่การงาน ตำแหน่ง เกียรติยศ การยอมรับ"},
    {"id": 5, "name": "ปราสาท", "valence": "ดีมาก", "theme": "ความมั่นคง ความสำเร็จ โอกาสใหญ่ในชีวิต"},
    {"id": 6, "name": "ราหู", "valence": "ควรระวัง", "theme": "ความผันผวน อารมณ์ การสื่อสาร หรือเอกสารสัญญา"},
    {"id": 7, "name": "ฉัตรทอง", "valence": "ดีมาก", "theme": "ชื่อเสียง ความรุ่งเรือง โชคลาภและผู้ใหญ่อุปถัมภ์"},
    {"id": 8, "name": "เทวดาขี่เต่า", "valence": "ปานกลางค่อนดี", "theme": "ความสำเร็จแบบค่อยเป็นค่อยไป อาศัยความอดทนและสติ"},
    {"id": 9, "name": "คนต้องขื่อคา", "valence": "ควรระวัง", "theme": "ความอึดอัด ภาระผูกพัน ข้อจำกัดที่ต้องค่อยๆ คลี่คลาย"},
    {"id": 10, "name": "พ่อมด", "valence": "ปานกลาง", "theme": "ต้องใช้ไหวพริบ รอบคอบในการตัดสินใจและคบหาผู้คน"},
    {"id": 11, "name": "แม่มด", "valence": "ปานกลาง", "theme": "ความสัมพันธ์ การประสานงาน การได้รับความช่วยเหลือหรือคำเตือนจากคนใกล้ชิด"},
    {"id": 12, "name": "นาคราช", "valence": "ควรระวัง", "theme": "ความใจร้อน สุขภาพ การเดินทาง และความขัดแย้ง"},
]

# 12 Thai zodiac years with classical elemental nature & compatibility groups
ZODIAC_METADATA: dict[int, dict[str, Any]] = {
    1: {"name": "ปีชวด", "element": "น้ำ", "allies": ["ปีมะโรง", "ปีวอก"], "clash": "ปีมะเมีย"},
    2: {"name": "ปีฉลู", "element": "ดิน", "allies": ["ปีมะเส็ง", "ปีระกา"], "clash": "ปีมะแม"},
    3: {"name": "ปีขาล", "element": "ไม้", "allies": ["ปีมะเมีย", "ปีจอ"], "clash": "ปีวอก"},
    4: {"name": "ปีเถาะ", "element": "ไม้", "allies": ["ปีมะแม", "ปีกุน"], "clash": "ปีระกา"},
    5: {"name": "ปีมะโรง", "element": "ทอง", "allies": ["ปีชวด", "ปีวอก"], "clash": "ปีจอ"},
    6: {"name": "ปีมะเส็ง", "element": "ไฟ", "allies": ["ปีฉลู", "ปีระกา"], "clash": "ปีกุน"},
    7: {"name": "ปีมะเมีย", "element": "ไฟ", "allies": ["ปีขาล", "ปีจอ"], "clash": "ปีชวด"},
    8: {"name": "ปีมะแม", "element": "ทอง", "allies": ["ปีเถาะ", "ปีกุน"], "clash": "ปีฉลู"},
    9: {"name": "ปีวอก", "element": "เหล็ก", "allies": ["ปีชวด", "ปีมะโรง"], "clash": "ปีขาล"},
    10: {"name": "ปีระกา", "element": "เหล็ก", "allies": ["ปีฉลู", "ปีมะเส็ง"], "clash": "ปีเถาะ"},
    11: {"name": "ปีจอ", "element": "ดิน", "allies": ["ปีขาล", "ปีมะเมีย"], "clash": "ปีมะโรง"},
    12: {"name": "ปีกุน", "element": "น้ำ", "allies": ["ปีเถาะ", "ปีมะแม"], "clash": "ปีมะเส็ง"},
}

# Maha Taksa 8-direction clockwise planetary cycle
TAKSA_PLANET_ORDER: list[int] = [1, 2, 3, 4, 7, 5, 8, 6]

TAKSA_ROLES: list[str] = [
    "บริวาร", "อายุ", "เดช", "ศรี", "มูละ", "อุตสาหะ", "มนตรี", "กาลกิณี"
]

TAKSA_PLANET_INFO: dict[int, dict[str, Any]] = {
    1: {"name": "อาทิตย์", "power": 6, "direction": "ตะวันออกเฉียงเหนือ (อีสาน)"},
    2: {"name": "จันทร์", "power": 15, "direction": "ตะวันออก (บูรพา)"},
    3: {"name": "อังคาร", "power": 8, "direction": "ตะวันออกเฉียงใต้ (อาคเนย์)"},
    4: {"name": "พุธ (กลางวัน)", "power": 17, "direction": "ใต้ (ทักษิณ)"},
    7: {"name": "เสาร์", "power": 10, "direction": "ตะวันตกเฉียงใต้ (หรดี)"},
    5: {"name": "พฤหัสบดี", "power": 19, "direction": "ตะวันตก (ประจิม)"},
    8: {"name": "ราหู (พุธกลางคืน)", "power": 12, "direction": "ตะวันตกเฉียงเหนือ (พายัพ)"},
    6: {"name": "ศุกร์", "power": 21, "direction": "เหนือ (อุดร)"},
}

TOTAL_SAWOEI_YEARS = 108  # 6 + 15 + 8 + 17 + 10 + 19 + 12 + 21


def _normalize_gender(gender: Optional[str]) -> str:
    if not gender:
        return "unspecified"
    g = gender.strip().lower()
    if g in ("male", "m", "ชาย", "ผู้ชาย"):
        return "male"
    if g in ("female", "f", "หญิง", "ผู้หญิง"):
        return "female"
    return "unspecified"


def _lunar_month_season_group(lunar_month_num: int) -> str:
    m = 8 if lunar_month_num == 88 else lunar_month_num
    if m in (5, 6, 7):
        return "กลุ่มเดือน 5-6-7"
    if m in (8, 9, 10):
        return "กลุ่มเดือน 8-9-10"
    if m in (11, 12, 1):
        return "กลุ่มเดือน 11-12-1"
    return "กลุ่มเดือน 2-3-4"


def calculate_maha_taksa(
    birth_taksa_planet: int,
    age_yang: Optional[int] = None,
) -> dict[str, Any]:
    """
    Calculate Natal Maha Taksa (ทักษาเดิม) and optional Transit Maha Taksa (ทักษาจร).
    birth_taksa_planet is in TAKSA_PLANET_ORDER (8 = Wednesday night Rahu).
    """
    start_idx = TAKSA_PLANET_ORDER.index(birth_taksa_planet)

    def _build_taksa_map(anchor_idx: int) -> dict[str, Any]:
        role_to_planet: dict[str, dict[str, Any]] = {}
        planet_to_role: dict[int, str] = {}
        for i, role in enumerate(TAKSA_ROLES):
            p = TAKSA_PLANET_ORDER[(anchor_idx + i) % 8]
            info = TAKSA_PLANET_INFO[p]
            role_to_planet[role] = {
                "planet_num": p,
                "planet_th": info["name"],
                "direction": info["direction"],
            }
            planet_to_role[p] = role
        return {
            "anchor_planet": TAKSA_PLANET_ORDER[anchor_idx],
            "anchor_planet_th": TAKSA_PLANET_INFO[TAKSA_PLANET_ORDER[anchor_idx]]["name"],
            "by_role": role_to_planet,
            "by_planet": {str(k): v for k, v in planet_to_role.items()},
            "_planet_to_role_int": planet_to_role,
        }

    natal = _build_taksa_map(start_idx)
    transit = None
    if age_yang is not None:
        transit_anchor_idx = (start_idx + (age_yang - 1)) % 8
        transit = _build_taksa_map(transit_anchor_idx)

    return {
        "natal": natal,
        "transit": transit,
    }


def calculate_sawoei_ayu(
    birth_taksa_planet: int,
    exact_age_years: float,
) -> dict[str, Any]:
    """
    Calculate Phra Sawoei Ayu (พระเสวยอายุ — Major Planetary Period)
    and Phra Saek (พระแทรก — Sub-Period) in the traditional 108-year cycle.
    """
    start_idx = TAKSA_PLANET_ORDER.index(birth_taksa_planet)
    age_in_cycle = exact_age_years % TOTAL_SAWOEI_YEARS

    elapsed = 0.0
    major_planet = birth_taksa_planet
    major_start = 0.0
    major_duration = 0.0

    for step in range(8):
        p = TAKSA_PLANET_ORDER[(start_idx + step) % 8]
        dur = float(TAKSA_PLANET_INFO[p]["power"])
        if age_in_cycle < elapsed + dur or step == 7:
            major_planet = p
            major_start = elapsed
            major_duration = dur
            break
        elapsed += dur

    # Sub-period (พระแทรก): starts from major_planet, duration = (P_major * P_sub) / 108
    major_idx = TAKSA_PLANET_ORDER.index(major_planet)
    age_into_major = age_in_cycle - major_start

    sub_elapsed = 0.0
    sub_planet = major_planet
    sub_start = 0.0
    sub_duration = 0.0

    for step in range(8):
        p_sub = TAKSA_PLANET_ORDER[(major_idx + step) % 8]
        dur_sub = (major_duration * float(TAKSA_PLANET_INFO[p_sub]["power"])) / TOTAL_SAWOEI_YEARS
        if age_into_major < sub_elapsed + dur_sub or step == 7:
            sub_planet = p_sub
            sub_start = major_start + sub_elapsed
            sub_duration = dur_sub
            break
        sub_elapsed += dur_sub

    return {
        "exact_age_years": round(exact_age_years, 2),
        "major_planet_num": major_planet,
        "major_planet_th": TAKSA_PLANET_INFO[major_planet]["name"],
        "major_age_range": [round(major_start, 2), round(major_start + major_duration, 2)],
        "sub_planet_num": sub_planet,
        "sub_planet_th": TAKSA_PLANET_INFO[sub_planet]["name"],
        "sub_age_range": [round(sub_start, 2), round(sub_start + sub_duration, 2)],
    }


def calculate_phrommachat_natal(
    resolved: ResolvedAstrologicalDate,
    gender: Optional[str] = None,
) -> dict[str, Any]:
    """
    Calculate Natal Phrommachat baseline (ปีนักษัตร-ธาตุ, ช่วงเดือน, ทักษาเดิม, เศษโชคกำเนิด).
    """
    day: CalendarDay = resolved.astrological_day
    norm_gender = _normalize_gender(gender)

    # Determine Maha Taksa anchor planet (Wednesday night -> 8 Rahu)
    birth_taksa_planet = 8 if resolved.is_wednesday_night_rahu else day.weekday_num
    taksa = calculate_maha_taksa(birth_taksa_planet, age_yang=None)

    zodiac_meta = ZODIAC_METADATA[day.zodiac_year_num]
    lunar_month_eff = 8 if day.lunar_month_num == 88 else day.lunar_month_num
    season_group = _lunar_month_season_group(day.lunar_month_num)

    # Classical birth luck remainder: ((year + month + day) * 3) % 7
    birth_luck_remainder = ((day.zodiac_year_num + lunar_month_eff + day.weekday_num) * 3) % 7

    daytime_label = (
        "กลางวัน"
        if resolved.is_daytime_birth is True
        else ("กลางคืน" if resolved.is_daytime_birth is False else "ไม่ระบุเวลาเกิด")
    )

    return {
        "system": "พรหมชาติและมหาทักษา",
        "gender": norm_gender,
        "zodiac": {
            "year_num": day.zodiac_year_num,
            "year_th": zodiac_meta["name"],
            "element": zodiac_meta["element"],
            "allies": zodiac_meta["allies"],
            "clash_year": zodiac_meta["clash"],
            "lunar_season_group": season_group,
            "birth_period": daytime_label,
        },
        "birth_taksa_planet": birth_taksa_planet,
        "birth_taksa_planet_th": TAKSA_PLANET_INFO[birth_taksa_planet]["name"],
        "is_wednesday_night_rahu": resolved.is_wednesday_night_rahu,
        "maha_taksa_natal": {
            "anchor_planet": taksa["natal"]["anchor_planet"],
            "anchor_planet_th": taksa["natal"]["anchor_planet_th"],
            "by_role": taksa["natal"]["by_role"],
            "by_planet": taksa["natal"]["by_planet"],
        },
        "birth_luck_remainder": birth_luck_remainder,
    }


def calculate_phrommachat_transit(
    natal_phrommachat: dict[str, Any],
    birth_date: datetime.date,
    target_date: datetime.date,
) -> dict[str, Any]:
    """
    Calculate Annual Phrommachat Wheel station (ตกภูมิ 12 เรือน),
    Transit Maha Taksa (ทักษาจร), Phra Sawoei Ayu / Phra Saek (พระเสวยอายุ/แทรก),
    and Yearly Luck Remainder (เศษโชคลาภปี) for a target date.
    """
    completed_age, age_yang = compute_age_yang(birth_date, target_date)
    exact_age_years = max(0.0, (target_date - birth_date).days / 365.2425)

    norm_gender = natal_phrommachat["gender"]
    birth_taksa_planet = natal_phrommachat["birth_taksa_planet"]

    # 12-station Phrommachat Wheel
    # Male: clockwise from station 1 (เจดีย์); Female: counter-clockwise from station 1
    if norm_gender == "female":
        station_idx = (-(age_yang - 1)) % 12
        direction_th = "เวียนซ้าย (หญิง)"
    elif norm_gender == "male":
        station_idx = (age_yang - 1) % 12
        direction_th = "เวียนขวา (ชาย)"
    else:
        # Provide clockwise primary with note
        station_idx = (age_yang - 1) % 12
        direction_th = "เวียนขวา (ค่ามาตรฐานกรณีไม่ระบุเพศ)"

    station = PHROMMACHAT_STATIONS[station_idx]

    # Transit Maha Taksa
    taksa_full = calculate_maha_taksa(birth_taksa_planet, age_yang=age_yang)
    taksa_transit = taksa_full["transit"]

    # Phra Sawoei Ayu & Phra Saek
    sawoei = calculate_sawoei_ayu(birth_taksa_planet, exact_age_years)

    # Yearly luck remainder: (age_yang * 12) % 7 (0 -> 7)
    raw_rem = (age_yang * 12) % 7
    yearly_luck_remainder = 7 if raw_rem == 0 else raw_rem

    return {
        "target_date": target_date.isoformat(),
        "completed_age": completed_age,
        "age_yang": age_yang,
        "wheel_direction": direction_th,
        "phrommachat_station": station,
        "maha_taksa_transit": {
            "anchor_planet": taksa_transit["anchor_planet"],
            "anchor_planet_th": taksa_transit["anchor_planet_th"],
            "by_role": taksa_transit["by_role"],
            "by_planet": taksa_transit["by_planet"],
        },
        "sawoei_ayu": sawoei,
        "yearly_luck_remainder": yearly_luck_remainder,
    }

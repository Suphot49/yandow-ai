"""
Engine 3: Thai Sidereal Zodiac (โหราศาสตร์ไทยจักราศี ระบบลาหิรี / นิรายนะ)
for YANDOW AI (ญาณดาว).

Uses Swiss Ephemeris (`pyswisseph`) with Lahiri Ayanamsa (`SIDM_LAHIRI`),
Moshier built-in ephemeris (no external `.se1` files required), Whole Sign Houses,
traditional Thai planetary dignities (เกษตร, อุจจ์, ประ, นิจ), and live Transits.
"""

from __future__ import annotations

import datetime
from typing import Any, Optional

import swisseph as swe

from yandow.engine.calendar_loader import (
    ResolvedAstrologicalDate,
    resolve_province_coords,
)

# 12 Thai zodiac signs (0 = เมษ .. 11 = มีน)
ZODIAC_SIGNS: list[dict[str, Any]] = [
    {"index": 0, "name_th": "เมษ", "name_en": "Aries", "element": "ไฟ", "ruler": 3, "ruler_th": "อังคาร"},
    {"index": 1, "name_th": "พฤษภ", "name_en": "Taurus", "element": "ดิน", "ruler": 6, "ruler_th": "ศุกร์"},
    {"index": 2, "name_th": "เมถุน", "name_en": "Gemini", "element": "ลม", "ruler": 4, "ruler_th": "พุธ"},
    {"index": 3, "name_th": "กรกฎ", "name_en": "Cancer", "element": "น้ำ", "ruler": 2, "ruler_th": "จันทร์"},
    {"index": 4, "name_th": "สิงห์", "name_en": "Leo", "element": "ไฟ", "ruler": 1, "ruler_th": "อาทิตย์"},
    {"index": 5, "name_th": "กันย์", "name_en": "Virgo", "element": "ดิน", "ruler": 4, "ruler_th": "พุธ"},
    {"index": 6, "name_th": "ตุลย์", "name_en": "Libra", "element": "ลม", "ruler": 6, "ruler_th": "ศุกร์"},
    {"index": 7, "name_th": "พิจิก", "name_en": "Scorpio", "element": "น้ำ", "ruler": 3, "ruler_th": "อังคาร"},
    {"index": 8, "name_th": "ธนู", "name_en": "Sagittarius", "element": "ไฟ", "ruler": 5, "ruler_th": "พฤหัสบดี"},
    {"index": 9, "name_th": "มังกร", "name_en": "Capricorn", "element": "ดิน", "ruler": 7, "ruler_th": "เสาร์"},
    {"index": 10, "name_th": "กุมภ์", "name_en": "Aquarius", "element": "ลม", "ruler": 8, "ruler_th": "ราหู"},
    {"index": 11, "name_th": "มีน", "name_en": "Pisces", "element": "น้ำ", "ruler": 5, "ruler_th": "พฤหัสบดี"},
]

# 12 Whole-Sign Houses in Thai Astrology (1..12)
THAI_HOUSES: list[dict[str, str]] = [
    {"num": 1, "name_th": "ตนุ", "theme": "ตัวตน บุคลิกภาพ ภาพรวมชีวิต"},
    {"num": 2, "name_th": "กดุมภะ", "theme": "การเงิน รายได้ ทรัพย์สิน"},
    {"num": 3, "name_th": "สหัชชะ", "theme": "พี่น้อง เพื่อนฝูง การสื่อสาร การเดินทางใกล้"},
    {"num": 4, "name_th": "พันธุ", "theme": "ครอบครัว บ้าน ที่ดิน ฐานะความมั่นคง"},
    {"num": 5, "name_th": "ปุตตะ", "theme": "บุตร บริวาร ความรักใหม่ โครงการใหม่ การลงทุน"},
    {"num": 6, "name_th": "อริ", "theme": "อุปสรรค คู่แข่ง หนี้สิน การแก้ปัญหา สุขภาพ"},
    {"num": 7, "name_th": "ปัตนิ", "theme": "คู่ครอง คนรัก หุ้นส่วน คู่สัญญา"},
    {"num": 8, "name_th": "มรณะ", "theme": "การเปลี่ยนแปลงใหญ่ การเดินทางไกล สุขภาพ มรดก"},
    {"num": 9, "name_th": "สุภะ", "theme": "ความเจริญก้าวหน้า ผู้ใหญ่สนับสนุน การศึกษา ต่างประเทศ"},
    {"num": 10, "name_th": "กัมมะ", "theme": "หน้าที่การงาน อาชีพ ชื่อเสียง ความรับผิดชอบ"},
    {"num": 11, "name_th": "ลาภะ", "theme": "โชคลาภ ผลตอบแทน ความสำเร็จ มิตรสหาย"},
    {"num": 12, "name_th": "วินาศ", "theme": "เรื่องเบื้องหลัง การปลีกวิเวก ค่าใช้จ่ายแฝง ความเสียหายที่ต้องระวัง"},
]

# 10 Thai traditional planets (Swiss Ephemeris IDs)
THAI_PLANETS: list[tuple[int, str, Optional[int]]] = [
    (1, "อาทิตย์", swe.SUN),
    (2, "จันทร์", swe.MOON),
    (3, "อังคาร", swe.MARS),
    (4, "พุธ", swe.MERCURY),
    (5, "พฤหัสบดี", swe.JUPITER),
    (6, "ศุกร์", swe.VENUS),
    (7, "เสาร์", swe.SATURN),
    (8, "ราหู", swe.MEAN_NODE),
    (9, "เกตุ", None),  # South Node (Rahu + 180 deg in Lahiri Sidereal)
    (0, "มฤตยู", swe.URANUS),
]

# Universal Thai Planetary Dignities (เกษตร, อุจจ์, ประ, นิจ)
DIGNITY_KASET: dict[int, set[int]] = {
    1: {4}, 2: {3}, 3: {0, 7}, 4: {2, 5},
    5: {8, 11}, 6: {1, 6}, 7: {9}, 8: {10},
}
DIGNITY_UCH: dict[int, set[int]] = {
    1: {0}, 2: {1}, 3: {9}, 4: {5},
    5: {3}, 6: {11}, 7: {6}, 8: {7},
}
DIGNITY_PRA: dict[int, set[int]] = {
    1: {10}, 2: {9}, 3: {6, 1}, 4: {8, 11},
    5: {2, 5}, 6: {7, 0}, 7: {3}, 8: {4},
}
DIGNITY_NIT: dict[int, set[int]] = {
    1: {6}, 2: {7}, 3: {3}, 4: {11},
    5: {9}, 6: {5}, 7: {0}, 8: {1},
}

# Slow-moving major transit planets most impactful in Thai astrology
MAJOR_TRANSIT_PLANETS: set[int] = {5, 7, 8, 0}  # พฤหัส, เสาร์, ราหู, มฤตยู

SWE_FLAGS = swe.FLG_MOSEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED


def _parse_utc_offset_hours(utc_offset_str: str) -> float:
    """Parse '+07:00' or '+06:42:04' into signed float hours."""
    s = utc_offset_str.strip()
    sign = -1.0 if s.startswith("-") else 1.0
    s = s.lstrip("+-")
    parts = [int(p) for p in s.split(":")]
    hours = parts[0]
    minutes = parts[1] if len(parts) > 1 else 0
    seconds = parts[2] if len(parts) > 2 else 0
    return sign * (hours + minutes / 60.0 + seconds / 3600.0)


def _to_julian_day_ut(
    civil_date: datetime.date,
    civil_time: datetime.time,
    utc_offset_hours: float = 7.0,
) -> float:
    local_hour = (
        civil_time.hour
        + civil_time.minute / 60.0
        + civil_time.second / 3600.0
    )
    ut_hour = local_hour - utc_offset_hours
    return swe.julday(civil_date.year, civil_date.month, civil_date.day, ut_hour)


def _get_dignities(planet_num: int, sign_idx: int) -> list[str]:
    dignities: list[str] = []
    if sign_idx in DIGNITY_KASET.get(planet_num, set()):
        dignities.append("เกษตร")
    if sign_idx in DIGNITY_UCH.get(planet_num, set()):
        dignities.append("อุจจ์")
    if sign_idx in DIGNITY_PRA.get(planet_num, set()):
        dignities.append("ประ")
    if sign_idx in DIGNITY_NIT.get(planet_num, set()):
        dignities.append("นิจ")
    return dignities


def _format_deg_in_sign(lon: float) -> tuple[int, float, str]:
    sign_idx = int(lon // 30) % 12
    deg = lon % 30.0
    d_int = int(deg)
    m_int = int((deg - d_int) * 60)
    return sign_idx, round(deg, 2), f"{d_int}°{m_int:02d}'"


def _compute_planets_at_jd(
    jd_ut: float,
    lagna_sign_idx: Optional[int] = None,
) -> list[dict[str, Any]]:
    swe.set_sid_mode(swe.SIDM_LAHIRI)

    planets_out: list[dict[str, Any]] = []
    rahu_lon = 0.0

    for p_num, p_name, swe_id in THAI_PLANETS:
        if swe_id is not None:
            pos, _ = swe.calc_ut(jd_ut, swe_id, SWE_FLAGS)
            lon = pos[0] % 360.0
            speed = pos[3]
            if p_num == 8:
                rahu_lon = lon
        else:
            # Ketu (9) = South Node opposite Rahu in Lahiri Sidereal
            lon = (rahu_lon + 180.0) % 360.0
            speed = -0.053

        sign_idx, deg_in_sign, dms = _format_deg_in_sign(lon)
        sign_info = ZODIAC_SIGNS[sign_idx]
        is_retrograde = (p_num in (0, 3, 4, 5, 6, 7)) and (speed < 0)

        house_num: Optional[int] = None
        house_th: Optional[str] = None
        if lagna_sign_idx is not None:
            house_num = ((sign_idx - lagna_sign_idx) % 12) + 1
            house_th = THAI_HOUSES[house_num - 1]["name_th"]

        planets_out.append(
            {
                "planet_num": p_num,
                "planet_th": p_name,
                "longitude": round(lon, 4),
                "sign_index": sign_idx,
                "sign_th": sign_info["name_th"],
                "sign_element": sign_info["element"],
                "degree_in_sign": deg_in_sign,
                "degree_dms": dms,
                "is_retrograde": is_retrograde,
                "dignities": _get_dignities(p_num, sign_idx),
                "house_num": house_num,
                "house_th": house_th,
            }
        )

    return planets_out


def calculate_thai_zodiac_natal(
    resolved: ResolvedAstrologicalDate,
    birth_province: Optional[str] = None,
) -> dict[str, Any]:
    """
    Calculate Natal Thai Sidereal Zodiac Chart (ระบบลาหิรี / นิรายนะ).
    - If `birth_time_known=True`, computes exact Lagna (ลัคนา) & 12 Whole-Sign Houses.
    - If `birth_time_known=False`, computes planetary positions at local noon (12:00)
      and leaves Lagna/houses explicitly null (no guessing).
    """
    swe.set_sid_mode(swe.SIDM_LAHIRI)

    province_th, lat, lng = resolve_province_coords(birth_province)
    utc_offset_hours = _parse_utc_offset_hours(resolved.civil_day.utc_offset)

    calc_time = (
        resolved.civil_time
        if (resolved.birth_time_known and resolved.civil_time is not None)
        else datetime.time(12, 0, 0)
    )
    jd_ut = _to_julian_day_ut(resolved.civil_date, calc_time, utc_offset_hours)
    ayanamsa = swe.get_ayanamsa_ut(jd_ut)

    lagna: Optional[dict[str, Any]] = None
    lagna_sign_idx: Optional[int] = None
    houses_map: Optional[list[dict[str, Any]]] = None

    if resolved.birth_time_known and resolved.civil_time is not None:
        _, ascmc = swe.houses_ex(jd_ut, lat, lng, b"W", swe.FLG_SIDEREAL)
        asc_lon = ascmc[0] % 360.0
        lagna_sign_idx, asc_deg, asc_dms = _format_deg_in_sign(asc_lon)
        lagna_sign = ZODIAC_SIGNS[lagna_sign_idx]
        lagna = {
            "longitude": round(asc_lon, 4),
            "sign_index": lagna_sign_idx,
            "sign_th": lagna_sign["name_th"],
            "sign_en": lagna_sign["name_en"],
            "element": lagna_sign["element"],
            "ruler_num": lagna_sign["ruler"],
            "ruler_th": lagna_sign["ruler_th"],
            "degree_in_sign": asc_deg,
            "degree_dms": asc_dms,
        }
        houses_map = []
        for h_idx in range(12):
            s_idx = (lagna_sign_idx + h_idx) % 12
            s_info = ZODIAC_SIGNS[s_idx]
            h_info = THAI_HOUSES[h_idx]
            houses_map.append(
                {
                    "house_num": h_info["num"],
                    "house_th": h_info["name_th"],
                    "sign_index": s_idx,
                    "sign_th": s_info["name_th"],
                    "lord_num": s_info["ruler"],
                    "lord_th": s_info["ruler_th"],
                }
            )

    planets = _compute_planets_at_jd(jd_ut, lagna_sign_idx=lagna_sign_idx)

    # Identify Sun sign & Moon sign
    sun = next(p for p in planets if p["planet_num"] == 1)
    moon = next(p for p in planets if p["planet_num"] == 2)

    # Collect strong & debilitated dignities
    dignity_highlights = [
        {
            "planet_num": p["planet_num"],
            "planet_th": p["planet_th"],
            "sign_th": p["sign_th"],
            "house_th": p["house_th"],
            "dignities": p["dignities"],
        }
        for p in planets
        if p["dignities"]
    ]

    return {
        "system": "โหราศาสตร์ไทยจักราศี (ลาหิรี / นิรายนะ)",
        "ayanamsa_mode": "LAHIRI",
        "ayanamsa_deg": round(ayanamsa, 4),
        "birth_location": {
            "province_th": province_th,
            "lat": lat,
            "lng": lng,
            "utc_offset": resolved.civil_day.utc_offset,
        },
        "lagna_available": lagna is not None,
        "lagna": lagna,
        "sun_sign_th": sun["sign_th"],
        "moon_sign_th": moon["sign_th"],
        "planets": planets,
        "houses": houses_map,
        "dignity_highlights": dignity_highlights,
    }


def calculate_thai_zodiac_transit(
    natal_zodiac: dict[str, Any],
    target_date: datetime.date,
    target_time: datetime.time = datetime.time(12, 0, 0),
) -> dict[str, Any]:
    """
    Calculate Sidereal Lahiri Transit Chart (ดาวจร) for a target date,
    mapping transit planets onto Natal Whole-Sign Houses (if Lagna is known)
    or Moon/Sun sign reference, and highlighting major slow-planet transits.
    """
    jd_ut = _to_julian_day_ut(target_date, target_time, utc_offset_hours=7.0)
    lagna_sign_idx = (
        natal_zodiac["lagna"]["sign_index"]
        if natal_zodiac.get("lagna_available") and natal_zodiac.get("lagna")
        else None
    )

    transit_planets = _compute_planets_at_jd(jd_ut, lagna_sign_idx=lagna_sign_idx)

    # Build major slow-planet transit highlights (พฤหัส 5, เสาร์ 7, ราหู 8, มฤตยู 0)
    natal_by_num = {p["planet_num"]: p for p in natal_zodiac["planets"]}
    major_transits: list[dict[str, Any]] = []

    for tp in transit_planets:
        if tp["planet_num"] not in MAJOR_TRANSIT_PLANETS:
            continue

        # Check sign-based conjunction (ทับ) or opposition (เล็ง) to Natal Sun/Moon/Lagna
        aspects: list[str] = []
        if lagna_sign_idx is not None:
            diff_lagna = (tp["sign_index"] - lagna_sign_idx) % 12
            if diff_lagna == 0:
                aspects.append("ทับลัคนา (กุมลัคนา)")
            elif diff_lagna == 6:
                aspects.append("เล็งลัคนา")

        for ref_num, ref_label in [
            (1, "อาทิตย์เดิม"),
            (2, "จันทร์เดิม"),
            (5, "พฤหัสบดีเดิม"),
        ]:
            ref_sign = natal_by_num[ref_num]["sign_index"]
            diff = (tp["sign_index"] - ref_sign) % 12
            if diff == 0:
                aspects.append(f"ทับ{ref_label}")
            elif diff == 6 and ref_num in (1, 2):
                aspects.append(f"เล็ง{ref_label}")

        # Classify house tone if lagna is available
        house_tone = None
        if tp["house_th"] in ("ตนุ", "กดุมภะ", "ปุตตะ", "ปัตนิ", "สุภะ", "กัมมะ", "ลาภะ"):
            house_tone = "ส่งเสริม/เด่น"
        elif tp["house_th"] in ("อริ", "มรณะ", "วินาศ"):
            house_tone = "ท้าทาย/ควรระวัง"
        elif tp["house_th"] is not None:
            house_tone = "ปานกลาง/เคลื่อนไหว"

        major_transits.append(
            {
                "planet_num": tp["planet_num"],
                "planet_th": tp["planet_th"],
                "sign_th": tp["sign_th"],
                "degree_dms": tp["degree_dms"],
                "is_retrograde": tp["is_retrograde"],
                "dignities": tp["dignities"],
                "house_num": tp["house_num"],
                "house_th": tp["house_th"],
                "house_tone": house_tone,
                "key_aspects": aspects,
            }
        )

    return {
        "target_date": target_date.isoformat(),
        "lagna_reference_used": lagna_sign_idx is not None,
        "planets": transit_planets,
        "major_transits": major_transits,
    }

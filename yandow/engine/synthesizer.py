"""
Unified 3-System Cross-Check Synthesizer for YANDOW AI (ญาณดาว).

Combines:
  1. Engine 1: เลข 7 ตัว 9 ฐาน + กาลโยค/ฤกษ์สะดวก
  2. Engine 2: พรหมชาติ + มหาทักษา + พระเสวยอายุ/พระแทรก
  3. Engine 3: โหราศาสตร์ไทยจักราศี ระบบลาหิรี / นิรายนะ

Separates cacheable Natal Chart JSON from live Transit + Convergence Signals
so backend services can cache `natal_chart_json` per profile and compute live
transits on demand in milliseconds.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Optional

from yandow.engine.calendar_loader import CalendarLookup, get_calendar_lookup
from yandow.engine.phrommachat import (
    calculate_phrommachat_natal,
    calculate_phrommachat_transit,
)
from yandow.engine.seven_numbers import (
    calculate_seven_numbers_natal,
    calculate_seven_numbers_transit,
    evaluate_personal_good_days,
)
from yandow.engine.thai_zodiac import (
    calculate_thai_zodiac_natal,
    calculate_thai_zodiac_transit,
)


@dataclass
class BirthProfileInput:
    """Clean birth input matching a profile in the database."""

    label: str  # e.g., "ดวงของฉัน", "คุณบี (แฟน)"
    birth_date: datetime.date
    birth_time: Optional[datetime.time] = None
    birth_time_known: bool = True
    gender: Optional[str] = None  # "male" / "female" / None
    birth_province: Optional[str] = "กรุงเทพมหานคร"


def build_natal_chart(
    profile: BirthProfileInput,
    calendar: Optional[CalendarLookup] = None,
) -> dict[str, Any]:
    """
    Build the complete cacheable Natal Chart across all 3 Thai astrology systems.
    """
    cal = calendar or get_calendar_lookup()
    resolved = cal.resolve_astrological_date(
        civil_date=profile.birth_date,
        civil_time=profile.birth_time,
        birth_time_known=profile.birth_time_known,
    )

    seven_natal = calculate_seven_numbers_natal(resolved)
    phrom_natal = calculate_phrommachat_natal(resolved, gender=profile.gender)
    zodiac_natal = calculate_thai_zodiac_natal(
        resolved, birth_province=profile.birth_province
    )

    return {
        "schema_version": "1.0",
        "brand": "ญาณดาว (YANDOW AI)",
        "profile_label": profile.label,
        "birth_input": {
            "civil_date": profile.birth_date.isoformat(),
            "civil_time": profile.birth_time.strftime("%H:%M")
            if (profile.birth_time_known and profile.birth_time)
            else None,
            "birth_time_known": profile.birth_time_known,
            "gender": phrom_natal["gender"],
            "birth_province": zodiac_natal["birth_location"]["province_th"],
        },
        "astrological_date_resolution": {
            "civil_weekday_th": resolved.civil_day.weekday_th,
            "astrological_weekday_th": resolved.astrological_day.weekday_th,
            "astrological_weekday_num": resolved.astrological_day.weekday_num,
            "sunrise_utc7": resolved.civil_day.sunrise_utc7,
            "is_before_sunrise": resolved.is_before_sunrise,
            "is_wednesday_night_rahu": resolved.is_wednesday_night_rahu,
            "lunar_display_th": (
                f"วัน{resolved.astrological_day.weekday_th} "
                f"{resolved.astrological_day.lunar_day_th} "
                f"{resolved.astrological_day.lunar_month_th} "
                f"{resolved.astrological_day.zodiac_year_th}"
            ),
        },
        "seven_numbers": seven_natal,
        "phrommachat": phrom_natal,
        "thai_zodiac": zodiac_natal,
    }


def _build_convergence_signals(
    seven_transit: dict[str, Any],
    phrom_transit: dict[str, Any],
    zodiac_transit: dict[str, Any],
) -> dict[str, Any]:
    """
    Cross-validate live transit signals across all 3 Thai astrology systems
    to surface shared momentum, supportive indicators, and caution points.
    """
    supportive_signals: list[str] = []
    caution_signals: list[str] = []

    # 1. Seven Numbers 9-Base transit signals
    c21 = seven_transit["cycle_21_active"]
    c7_b4 = seven_transit["cycle_7_active"]["base_4_power"]
    if c21["is_auspicious"]:
        supportive_signals.append(
            f"[เลข 7 ตัว] อายุย่าง {seven_transit['age_yang']} ปี ตกภพดี '{c21['house']}' (ดาว{c21['planet_th']})"
        )
    elif c21["is_challenged"]:
        caution_signals.append(
            f"[เลข 7 ตัว] อายุย่าง {seven_transit['age_yang']} ปี ตกภพท้าทาย '{c21['house']}' (ดาว{c21['planet_th']})"
        )
    if c7_b4["is_strong"]:
        supportive_signals.append(
            f"[เลข 7 ตัว] ฐานกำลังประจำปีเด่น: {c7_b4['label']} (ฐาน {c7_b4['value']})"
        )

    # 2. Phrommachat & Maha Taksa transit signals
    station = phrom_transit["phrommachat_station"]
    if station["valence"] in ("ดีมาก", "ดี"):
        supportive_signals.append(
            f"[พรหมชาติ] ตกเรือน '{station['name']}' ({station['valence']} — {station['theme']})"
        )
    elif station["valence"] == "ควรระวัง":
        caution_signals.append(
            f"[พรหมชาติ] ตกเรือน '{station['name']}' ({station['valence']} — {station['theme']})"
        )

    sawoei = phrom_transit["sawoei_ayu"]
    taksa_t = phrom_transit["maha_taksa_transit"]["by_planet"]
    major_role = taksa_t.get(str(sawoei["major_planet_num"]), "")
    sub_role = taksa_t.get(str(sawoei["sub_planet_num"]), "")
    if major_role in ("ศรี", "เดช", "มนตรี"):
        supportive_signals.append(
            f"[มหาทักษา] พระเสวยอายุ ({sawoei['major_planet_th']}) เป็น '{major_role}' จร"
        )
    elif major_role == "กาลกิณี":
        caution_signals.append(
            f"[มหาทักษา] พระเสวยอายุ ({sawoei['major_planet_th']}) เป็น 'กาลกิณี' จร ควรรอบคอบเป็นพิเศษ"
        )
    if sub_role == "กาลกิณี":
        caution_signals.append(
            f"[มหาทักษา] พระแทรก ({sawoei['sub_planet_th']}) เป็น 'กาลกิณี' จร ระวังเรื่องเฉพาะหน้า"
        )

    # 3. Thai Zodiac Lahiri major transits
    for mt in zodiac_transit["major_transits"]:
        aspects = mt["key_aspects"]
        if mt["planet_num"] == 5:  # พฤหัสบดี (Jupiter — primary benefic)
            if mt["house_tone"] == "ส่งเสริม/เด่น":
                supportive_signals.append(
                    f"[จักราศีลาหิรี] ดาวพฤหัสบดีจรเข้าภพ{mt['house_th']} (ราศี{mt['sign_th']}) ส่งเสริมโดดเด่น"
                )
            elif mt["house_tone"] == "ท้าทาย/ควรระวัง":
                caution_signals.append(
                    f"[จักราศีลาหิรี] ดาวพฤหัสบดีจรเข้าภพ{mt['house_th']} (ราศี{mt['sign_th']}) แรงหนุนลดลง ควรวางแผนรอบคอบ"
                )
            elif any(a in ("ทับพฤหัสบดีเดิม", "ทับอาทิตย์เดิม", "ทับจันทร์เดิม") for a in aspects):
                supportive_signals.append(
                    f"[จักราศีลาหิรี] ดาวพฤหัสบดีจรราศี{mt['sign_th']} ({', '.join(aspects)}) ส่งเสริมการเติบโตและโอกาสใหม่"
                )
        elif mt["planet_num"] in (7, 8):  # เสาร์ / ราหู
            hit_lagna = mt["house_th"] in ("ตนุ", "อริ", "มรณะ", "วินาศ") or any(
                "ทับลัคนา" in a or "เล็งลัคนา" in a for a in aspects
            )
            hit_lights = any(
                a in ("ทับอาทิตย์เดิม", "เล็งอาทิตย์เดิม", "ทับจันทร์เดิม", "เล็งจันทร์เดิม")
                for a in aspects
            )
            if hit_lagna or hit_lights:
                aspect_txt = f" ({', '.join(aspects)})" if aspects else ""
                house_txt = f"ภพ{mt['house_th']} " if mt["house_th"] else ""
                caution_signals.append(
                    f"[จักราศีลาหิรี] ดาว{mt['planet_th']}จร{house_txt}ราศี{mt['sign_th']}{aspect_txt} เน้นความอดทนและสติ"
                )
        elif mt["planet_num"] == 0:  # มฤตยู (Uranus — change/breakthrough)
            if any(a in ("ทับลัคนา (กุมลัคนา)", "ทับอาทิตย์เดิม", "ทับจันทร์เดิม") for a in aspects):
                caution_signals.append(
                    f"[จักราศีลาหิรี] ดาวมฤตยูจรราศี{mt['sign_th']} ({', '.join(aspects)}) จังหวะการเปลี่ยนแปลงและปรับตัว"
                )

    # Overall cross-validation tone
    sup_n = len(supportive_signals)
    cau_n = len(caution_signals)
    if sup_n >= 2 and cau_n == 0:
        overall_tone = "จังหวะส่งเสริมเด่นชัด (ทั้งหลายศาสตร์ชี้ตรงกัน)"
    elif cau_n >= 2 and sup_n == 0:
        overall_tone = "จังหวะควรตั้งรับและวางแผนรอบคอบ (หลายศาสตร์เตือนตรงกัน)"
    elif sup_n > cau_n:
        overall_tone = "จังหวะก้าวหน้ามีโอกาสดี แต่อย่าประมาทในจุดที่ต้องระวัง"
    elif cau_n > sup_n:
        overall_tone = "จังหวะท้าทายและปรับตัว มีบททดสอบแต่ยังหาทางออกได้"
    else:
        overall_tone = "จังหวะสมดุลและค่อยเป็นค่อยไป"

    return {
        "overall_momentum": overall_tone,
        "supportive_count": sup_n,
        "caution_count": cau_n,
        "supportive_signals": supportive_signals,
        "caution_signals": caution_signals,
    }


def build_full_reading_context(
    natal_chart: dict[str, Any],
    target_date: Optional[datetime.date] = None,
    include_good_days: bool = False,
    good_days_span: int = 14,
    calendar: Optional[CalendarLookup] = None,
) -> dict[str, Any]:
    """
    Combine a cached Natal Chart with live transits across all 3 systems
    plus Cross-Check Convergence Signals (and optional personal good days).
    """
    t_date = target_date or datetime.date.today()
    birth_date = datetime.date.fromisoformat(natal_chart["birth_input"]["civil_date"])

    seven_transit = calculate_seven_numbers_transit(
        natal_chart["seven_numbers"], birth_date, t_date
    )
    phrom_transit = calculate_phrommachat_transit(
        natal_chart["phrommachat"], birth_date, t_date
    )
    zodiac_transit = calculate_thai_zodiac_transit(
        natal_chart["thai_zodiac"], t_date
    )

    convergence = _build_convergence_signals(
        seven_transit, phrom_transit, zodiac_transit
    )

    result: dict[str, Any] = {
        "profile_label": natal_chart["profile_label"],
        "target_date": t_date.isoformat(),
        "natal": natal_chart,
        "transits": {
            "seven_numbers": seven_transit,
            "phrommachat": phrom_transit,
            "thai_zodiac": zodiac_transit,
        },
        "convergence_signals": convergence,
    }

    if include_good_days:
        natal_taksa_str = natal_chart["phrommachat"]["maha_taksa_natal"]["by_planet"]
        natal_taksa_int = {int(k): v for k, v in natal_taksa_str.items()}
        birth_wd = natal_chart["astrological_date_resolution"]["astrological_weekday_num"]
        result["personal_good_days"] = evaluate_personal_good_days(
            birth_weekday_num=birth_wd,
            taksa_natal_roles=natal_taksa_int,
            start_date=t_date,
            num_days=good_days_span,
            calendar=calendar,
        )

    return result

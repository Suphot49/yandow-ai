"""
Accuracy Verification Test Suite for YANDOW AI (ญาณดาว) 3-Astrology Engines.
"""

import datetime
import json

import pytest

from yandow.engine.calendar_loader import (
    get_calendar_lookup,
    load_thai_provinces,
    resolve_province_coords,
)
from yandow.engine.phrommachat import (
    calculate_maha_taksa,
    calculate_phrommachat_natal,
    calculate_phrommachat_transit,
    calculate_sawoei_ayu,
)
from yandow.engine.seven_numbers import (
    calculate_kalayok_for_date,
    calculate_seven_numbers_natal,
)
from yandow.engine.synthesizer import (
    BirthProfileInput,
    build_full_reading_context,
    build_natal_chart,
)
from yandow.engine.thai_zodiac import calculate_thai_zodiac_natal


def test_provinces_dataset_complete():
    provinces = load_thai_provinces()
    assert len(provinces) == 77
    name, lat, lng = resolve_province_coords("กทม")
    assert name == "กรุงเทพมหานคร"
    assert 13.0 < lat < 14.5
    assert 100.0 < lng < 101.0

    cm_name, cm_lat, cm_lng = resolve_province_coords("Chiang Mai")
    assert cm_name == "เชียงใหม่"
    assert cm_lat > 18.0


def test_sunrise_cutoff_and_seven_numbers_exact_9_bases():
    """
    Classical verification case:
    Civil birth: 22 Feb 1977 (BE 2520) at 05:06 (before sunrise ~06:38).
    Rolls back from Tuesday ขึ้น 5 ค่ำ to Monday ขึ้น 4 ค่ำ เดือน 4 ปีมะโรง -> Code 2-4-5.
    """
    cal = get_calendar_lookup()
    resolved = cal.resolve_astrological_date(
        datetime.date(1977, 2, 22), datetime.time(5, 6), birth_time_known=True
    )
    assert resolved.is_before_sunrise is True
    assert resolved.astrological_day.weekday_num == 2  # จันทร์
    assert resolved.astrological_day.lunar_month_num == 4
    assert resolved.astrological_day.zodiac_year_num == 5  # ปีมะโรง

    chart = calculate_seven_numbers_natal(resolved)
    assert chart["code"] == [2, 4, 5]
    bases = chart["bases"]
    assert bases["base_1"] == [2, 3, 4, 5, 6, 7, 1]
    assert bases["base_2"] == [4, 5, 6, 7, 1, 2, 3]
    assert bases["base_3"] == [5, 6, 7, 1, 2, 3, 4]
    assert bases["base_4"] == [11, 14, 17, 13, 9, 12, 8]
    assert bases["base_5"] == [4, 7, 3, 6, 2, 5, 1]
    assert bases["base_6"] == [1, 7, 6, 5, 4, 3, 2]
    assert bases["base_7"] == [2, 7, 5, 3, 1, 6, 4]
    assert bases["base_8"] == [4, 2, 7, 5, 3, 1, 6]
    assert bases["base_9"] == [2, 4, 6, 1, 3, 5, 7]

    # Same civil date AFTER sunrise stays Tuesday (3-4-5)
    resolved_after = cal.resolve_astrological_date(
        datetime.date(1977, 2, 22), datetime.time(7, 30), birth_time_known=True
    )
    assert resolved_after.is_before_sunrise is False
    assert calculate_seven_numbers_natal(resolved_after)["code"] == [3, 4, 5]


def test_leap_lunar_month_88_handling():
    """2026 (BE 2569) is an อธิกมาส year with เดือนแปดหลัง (88)."""
    cal = get_calendar_lookup()
    # Check August 1, 2026 (within เดือนแปดหลัง 88)
    day = cal.get_day(datetime.date(2026, 8, 1))
    assert day.lunar_month_num == 88

    resolved = cal.resolve_astrological_date(
        datetime.date(2026, 8, 1), datetime.time(10, 0), birth_time_known=True
    )
    seven = calculate_seven_numbers_natal(resolved)
    assert seven["astrological_birth"]["is_leap_month_88"] is True
    assert seven["code"][1] == 1  # effective month 8 -> (8-1)%7 + 1 = 1


def test_wednesday_night_rahu_detection():
    cal = get_calendar_lookup()
    # 2026-12-23 is Wednesday
    wed_day = cal.resolve_astrological_date(
        datetime.date(2026, 12, 23), datetime.time(10, 0), birth_time_known=True
    )
    assert wed_day.astrological_day.weekday_num == 4
    assert wed_day.is_wednesday_night_rahu is False

    wed_night = cal.resolve_astrological_date(
        datetime.date(2026, 12, 23), datetime.time(21, 30), birth_time_known=True
    )
    assert wed_night.astrological_day.weekday_num == 4
    assert wed_night.is_wednesday_night_rahu is True

    # Early Thursday 02:30 before sunrise -> astrological Wednesday night (Rahu 8)
    thu_early = cal.resolve_astrological_date(
        datetime.date(2026, 12, 24), datetime.time(2, 30), birth_time_known=True
    )
    assert thu_early.is_before_sunrise is True
    assert thu_early.astrological_day.weekday_num == 4
    assert thu_early.is_wednesday_night_rahu is True

    phrom = calculate_phrommachat_natal(thu_early, gender="female")
    assert phrom["birth_taksa_planet"] == 8


def test_kalayok_royal_almanac_benchmarks():
    # CS 1387 (Jan 1 – Apr 15, 2026)
    k1 = calculate_kalayok_for_date(datetime.date(2026, 3, 1))
    assert k1["chula_sakarat"] == 1387
    assert k1["thongchai_weekday"] == 6  # ศุกร์
    assert k1["athibodi_weekday"] == 6  # ศุกร์
    assert k1["ubat_weekday"] == 5  # พฤหัสบดี
    assert k1["lokawinat_weekday"] == 1  # อาทิตย์
    assert k1["thongchai_conflicts_lokawinat"] is False

    # CS 1388 (Apr 16, 2026 – Apr 15, 2027)
    k2 = calculate_kalayok_for_date(datetime.date(2026, 5, 1))
    assert k2["chula_sakarat"] == 1388
    assert k2["thongchai_weekday"] == 2  # จันทร์
    assert k2["athibodi_weekday"] == 7  # เสาร์
    assert k2["ubat_weekday"] == 1  # อาทิตย์
    assert k2["lokawinat_weekday"] == 2  # จันทร์
    assert k2["thongchai_conflicts_lokawinat"] is True


def test_phrommachat_wheel_taksa_and_sawoei_ayu():
    # Maha Taksa Sunday (1)
    taksa = calculate_maha_taksa(1)
    roles = taksa["natal"]["by_role"]
    assert roles["บริวาร"]["planet_num"] == 1
    assert roles["ศรี"]["planet_num"] == 4
    assert roles["กาลกิณี"]["planet_num"] == 6

    # Phra Sawoei Ayu Sunday (Sun=0..6, Moon=6..21, Mars=21..29)
    s1 = calculate_sawoei_ayu(1, 3.0)
    assert s1["major_planet_num"] == 1
    s2 = calculate_sawoei_ayu(1, 10.0)
    assert s2["major_planet_num"] == 2

    # Phrommachat 12-station wheel: Male clockwise vs Female counter-clockwise
    cal = get_calendar_lookup()
    birth = datetime.date(1995, 6, 15)
    resolved = cal.resolve_astrological_date(birth, datetime.time(9, 0), True)

    male_natal = calculate_phrommachat_natal(resolved, gender="male")
    female_natal = calculate_phrommachat_natal(resolved, gender="female")

    # Age yang = 2 (1 year + 1 month after birth)
    t_age2 = datetime.date(1996, 7, 15)
    m_tr = calculate_phrommachat_transit(male_natal, birth, t_age2)
    f_tr = calculate_phrommachat_transit(female_natal, birth, t_age2)
    assert m_tr["age_yang"] == 2
    assert m_tr["phrommachat_station"]["name"] == "ฉัตรเงิน"
    assert f_tr["phrommachat_station"]["name"] == "นาคราช"


def test_thai_zodiac_lahiri_known_and_unknown_birth_time():
    cal = get_calendar_lookup()
    # April 15 -> Sidereal Sun is just inside Aries (เมษ)
    r_known = cal.resolve_astrological_date(
        datetime.date(1992, 4, 15), datetime.time(9, 30), birth_time_known=True
    )
    z_known = calculate_thai_zodiac_natal(r_known, birth_province="เชียงใหม่")
    assert z_known["lagna_available"] is True
    assert z_known["sun_sign_th"] == "เมษ"
    assert len(z_known["planets"]) == 10
    assert len(z_known["houses"]) == 12

    # Check Rahu & Ketu are exactly 180 degrees apart
    rahu = next(p for p in z_known["planets"] if p["planet_num"] == 8)
    ketu = next(p for p in z_known["planets"] if p["planet_num"] == 9)
    diff = abs((ketu["longitude"] - rahu["longitude"]) % 360.0 - 180.0)
    assert diff < 0.01

    # Unknown birth time: no fake Lagna, planets still valid
    r_unknown = cal.resolve_astrological_date(
        datetime.date(1992, 4, 15), None, birth_time_known=False
    )
    z_unknown = calculate_thai_zodiac_natal(r_unknown, birth_province="กรุงเทพมหานคร")
    assert z_unknown["lagna_available"] is False
    assert z_unknown["lagna"] is None
    assert z_unknown["houses"] is None
    assert z_unknown["sun_sign_th"] == "เมษ"


def test_historical_pre_1920_timezone():
    cal = get_calendar_lookup()
    r = cal.resolve_astrological_date(
        datetime.date(1917, 1, 1), datetime.time(10, 0), birth_time_known=True
    )
    assert r.civil_day.utc_offset == "+06:42:04"
    z = calculate_thai_zodiac_natal(r, birth_province="กรุงเทพมหานคร")
    assert z["lagna_available"] is True


def test_end_to_end_3_system_synthesizer():
    profile = BirthProfileInput(
        label="ดวงตัวอย่าง (คุณเอ)",
        birth_date=datetime.date(1994, 11, 8),
        birth_time=datetime.time(4, 15),
        birth_time_known=True,
        gender="female",
        birth_province="กรุงเทพมหานคร",
    )
    natal = build_natal_chart(profile)
    full = build_full_reading_context(
        natal,
        target_date=datetime.date(2026, 12, 28),
        include_good_days=True,
        good_days_span=7,
    )

    assert full["profile_label"] == "ดวงตัวอย่าง (คุณเอ)"
    assert natal["astrological_date_resolution"]["is_before_sunrise"] is True
    assert len(full["personal_good_days"]) == 7
    assert "overall_momentum" in full["convergence_signals"]

    # Ensure clean JSON serialization for DB caching & LLM prompting
    serialized = json.dumps(full, ensure_ascii=False)
    assert len(serialized) > 1000

"""
Calendar & Sunrise Lookup Module for YANDOW AI (ญาณดาว).

Compiles the verified 151-year Thai Lunar Calendar (1917–2067 / BE 2460–2610)
and Bangkok Daily Sunrise Table into a fast indexed SQLite database
(`yandow/data/calendar_lookup.sqlite`), and resolves astrological day boundaries
using the traditional Thai sunrise cutoff rule.
"""

from __future__ import annotations

import csv
import datetime
import json
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CALENDAR_DATA_DIR = PROJECT_ROOT / "calendar_data"
YANDOW_DATA_DIR = PROJECT_ROOT / "yandow" / "data"

LUNAR_CSV_PATH = CALENDAR_DATA_DIR / "thai_lunar_calendar_2460_2610.csv"
SUNRISE_XLSX_PATH = CALENDAR_DATA_DIR / "ตารางเวลาพระอาทิตย์ขึ้น กรุงเทพฯ 1917-2067.xlsx"
SQLITE_DB_PATH = YANDOW_DATA_DIR / "calendar_lookup.sqlite"
PROVINCES_JSON_PATH = YANDOW_DATA_DIR / "thai_provinces.json"

THAI_TO_ARABIC = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")

GREGORIAN_MONTH_MAP: dict[str, int] = {
    "มกราคม": 1,
    "กุมภาพันธ์": 2,
    "มีนาคม": 3,
    "เมษายน": 4,
    "พฤษภาคม": 5,
    "มิถุนายน": 6,
    "กรกฎาคม": 7,
    "สิงหาคม": 8,
    "กันยายน": 9,
    "ตุลาคม": 10,
    "พฤศจิกายน": 11,
    "ธันวาคม": 12,
}

# Traditional Thai astrological weekday numbering: Sunday=1 .. Saturday=7
WEEKDAY_NAME_TO_NUM: dict[str, int] = {
    "อาทิตย์": 1,
    "จันทร์": 2,
    "อังคาร": 3,
    "พุธ": 4,
    "พฤหัสบดี": 5,
    "ศุกร์": 6,
    "เสาร์": 7,
}

ZODIAC_YEAR_TO_NUM: dict[str, int] = {
    "ปีชวด": 1,
    "ปีฉลู": 2,
    "ปีขาล": 3,
    "ปีเถาะ": 4,
    "ปีมะโรง": 5,
    "ปีมะเส็ง": 6,
    "ปีมะเมีย": 7,
    "ปีมะแม": 8,
    "ปีวอก": 9,
    "ปีระกา": 10,
    "ปีจอ": 11,
    "ปีกุน": 12,
}

LUNAR_MONTH_REGEX = re.compile(r"\(([๐-๙0-9]+)\)")
LUNAR_DAY_REGEX = re.compile(r"(ขึ้น|แรม)\s*([๐-๙0-9]+)\s*ค่ำ")


@dataclass(frozen=True)
class CalendarDay:
    gregorian_date: datetime.date
    be_year: int
    ce_year: int
    weekday_num: int  # 1=อาทิตย์ .. 7=เสาร์
    weekday_th: str
    zodiac_year_num: int  # 1=ชวด .. 12=กุน
    zodiac_year_th: str
    lunar_month_num: int  # 1..12, or 88 for เดือนแปดหลัง
    lunar_month_th: str
    lunar_phase: str  # "ขึ้น" or "แรม"
    lunar_day_num: int  # 1..15
    lunar_day_th: str
    sunrise_local: str  # HH:MM:SS
    sunrise_utc7: str  # HH:MM
    utc_offset: str  # e.g., "+07:00" or "+06:42:04"

    @property
    def sunrise_time(self) -> datetime.time:
        """Return sunrise time in Thailand standard UTC+7 as datetime.time."""
        parts = self.sunrise_utc7.split(":")
        hour = int(parts[0])
        minute = int(parts[1])
        sec = int(parts[2]) if len(parts) > 2 else 0
        return datetime.time(hour, minute, sec)


@dataclass(frozen=True)
class ResolvedAstrologicalDate:
    """Resolved calendar date after applying the Thai sunrise day boundary."""

    civil_date: datetime.date
    civil_time: Optional[datetime.time]
    birth_time_known: bool
    astrological_day: CalendarDay
    civil_day: CalendarDay
    is_before_sunrise: bool
    is_wednesday_night_rahu: bool  # พุธกลางคืน (พุธหลัง 18:00 ถึงก่อนอาทิตย์ขึ้นพฤหัส)
    is_daytime_birth: Optional[bool]  # กลางวัน (อาทิตย์ขึ้น–18:00) vs กลางคืน


def _thai_digits_to_int(text: str) -> int:
    return int(text.translate(THAI_TO_ARABIC))


def _format_excel_time(val: object, default_str: str = "06:00") -> str:
    if val is None:
        return default_str
    if isinstance(val, datetime.time):
        return val.strftime("%H:%M:%S")
    if isinstance(val, datetime.datetime):
        return val.strftime("%H:%M:%S")
    s = str(val).strip()
    return s if s else default_str


def build_calendar_sqlite(
    csv_path: Path = LUNAR_CSV_PATH,
    xlsx_path: Path = SUNRISE_XLSX_PATH,
    db_path: Path = SQLITE_DB_PATH,
) -> int:
    """
    Build indexed SQLite lookup table combining Thai lunar calendar CSV
    and Bangkok sunrise XLSX. Returns total inserted row count.
    """
    import openpyxl

    if not csv_path.exists():
        raise FileNotFoundError(f"Thai lunar CSV not found: {csv_path}")
    if not xlsx_path.exists():
        raise FileNotFoundError(f"Sunrise Excel not found: {xlsx_path}")

    # 1. Read sunrise table from Excel (read_only streaming mode for speed)
    sunrise_map: dict[str, tuple[str, str, str]] = {}
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    for idx, row in enumerate(ws.iter_rows(values_only=True)):
        if idx == 0:
            continue  # header
        raw_date = row[0]
        if raw_date is None:
            continue
        if isinstance(raw_date, (datetime.datetime, datetime.date)):
            date_iso = raw_date.strftime("%Y-%m-%d")
        else:
            date_iso = str(raw_date).strip()[:10]
        sunrise_local = _format_excel_time(row[3], "06:00:00")
        sunrise_utc7 = _format_excel_time(row[4], "06:00")[:5]
        utc_offset = str(row[5]).strip() if row[5] is not None else "+07:00"
        sunrise_map[date_iso] = (sunrise_local, sunrise_utc7, utc_offset)
    wb.close()

    # 2. Read Thai lunar calendar CSV and merge
    records: list[tuple] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            be_year = int(row["ปี พ.ศ."])
            ce_year = int(row["ปี ค.ศ."])
            month_num = GREGORIAN_MONTH_MAP[row["เดือน"].strip()]
            day_num = int(row["วันที่"])
            date_iso = f"{ce_year:04d}-{month_num:02d}-{day_num:02d}"

            weekday_th = row["วัน"].strip()
            weekday_num = WEEKDAY_NAME_TO_NUM[weekday_th]

            zodiac_year_th = row["ปีไทย"].strip()
            zodiac_year_num = ZODIAC_YEAR_TO_NUM[zodiac_year_th]

            lunar_month_th = row["เดือนไทย"].strip()
            m_match = LUNAR_MONTH_REGEX.search(lunar_month_th)
            if not m_match:
                raise ValueError(f"Cannot parse lunar month: {lunar_month_th}")
            lunar_month_num = _thai_digits_to_int(m_match.group(1))

            lunar_day_th = row["วันที่ไทย"].strip()
            d_match = LUNAR_DAY_REGEX.search(lunar_day_th)
            if not d_match:
                raise ValueError(f"Cannot parse lunar day: {lunar_day_th}")
            lunar_phase = d_match.group(1)
            lunar_day_num = _thai_digits_to_int(d_match.group(2))

            sunrise_local, sunrise_utc7, utc_offset = sunrise_map.get(
                date_iso, ("06:00:00", "06:00", "+07:00")
            )

            records.append(
                (
                    date_iso,
                    be_year,
                    ce_year,
                    weekday_num,
                    weekday_th,
                    zodiac_year_num,
                    zodiac_year_th,
                    lunar_month_num,
                    lunar_month_th,
                    lunar_phase,
                    lunar_day_num,
                    lunar_day_th,
                    sunrise_local,
                    sunrise_utc7,
                    utc_offset,
                )
            )

    # 3. Write atomically into SQLite
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE calendar_days (
                gregorian_date TEXT PRIMARY KEY,
                be_year INTEGER NOT NULL,
                ce_year INTEGER NOT NULL,
                weekday_num INTEGER NOT NULL,
                weekday_th TEXT NOT NULL,
                zodiac_year_num INTEGER NOT NULL,
                zodiac_year_th TEXT NOT NULL,
                lunar_month_num INTEGER NOT NULL,
                lunar_month_th TEXT NOT NULL,
                lunar_phase TEXT NOT NULL,
                lunar_day_num INTEGER NOT NULL,
                lunar_day_th TEXT NOT NULL,
                sunrise_local TEXT NOT NULL,
                sunrise_utc7 TEXT NOT NULL,
                utc_offset TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO calendar_days VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            records,
        )
        conn.execute("CREATE INDEX idx_be_year ON calendar_days(be_year)")
        conn.commit()
    finally:
        conn.close()

    return len(records)


class CalendarLookup:
    """Fast read-only lookup for Thai Lunar Calendar + Sunrise times."""

    def __init__(self, db_path: Path = SQLITE_DB_PATH) -> None:
        if not db_path.exists():
            raise FileNotFoundError(
                f"Calendar SQLite DB not found at {db_path}. "
                "Run `python -m yandow.engine.calendar_loader` to build it."
            )
        self.db_path = db_path
        self._conn = sqlite3.connect(
            f"file:{db_path}?mode=ro", uri=True, check_same_thread=False
        )

    def get_day(self, target_date: datetime.date) -> CalendarDay:
        iso = target_date.isoformat()
        cur = self._conn.execute(
            "SELECT * FROM calendar_days WHERE gregorian_date = ?", (iso,)
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(
                f"Date {iso} is outside supported calendar range (1917-01-01 to 2067-12-31)."
            )
        return CalendarDay(
            gregorian_date=datetime.date.fromisoformat(row[0]),
            be_year=row[1],
            ce_year=row[2],
            weekday_num=row[3],
            weekday_th=row[4],
            zodiac_year_num=row[5],
            zodiac_year_th=row[6],
            lunar_month_num=row[7],
            lunar_month_th=row[8],
            lunar_phase=row[9],
            lunar_day_num=row[10],
            lunar_day_th=row[11],
            sunrise_local=row[12],
            sunrise_utc7=row[13],
            utc_offset=row[14],
        )

    def resolve_astrological_date(
        self,
        civil_date: datetime.date,
        civil_time: Optional[datetime.time] = None,
        birth_time_known: bool = True,
    ) -> ResolvedAstrologicalDate:
        """
        Apply the traditional Thai astrology sunrise cutoff rule:
        - If birth_time_known and civil_time < sunrise_time of civil_date,
          the astrological day rolls back to the previous calendar day.
        - Also determines Wednesday night (Rahu / พุธกลางคืน: Wed 18:00 – Thu sunrise)
          and daytime vs nighttime birth (sunrise – 18:00).
        """
        civil_day = self.get_day(civil_date)

        is_before_sunrise = False
        astrological_day = civil_day
        is_daytime_birth: Optional[bool] = None

        if birth_time_known and civil_time is not None:
            sunrise_t = civil_day.sunrise_time
            if civil_time < sunrise_t:
                is_before_sunrise = True
                prev_date = civil_date - datetime.timedelta(days=1)
                astrological_day = self.get_day(prev_date)
                is_daytime_birth = False
            else:
                # Daytime: from sunrise until 18:00 (approximate sunset boundary)
                is_daytime_birth = civil_time < datetime.time(18, 0, 0)

        # พุธกลางคืน (พระราหู 8): astrological weekday is พุธ (4) AND nighttime (after 18:00 Wed or before sunrise Thu)
        is_wednesday_night_rahu = (
            astrological_day.weekday_num == 4
            and is_daytime_birth is False
        )

        return ResolvedAstrologicalDate(
            civil_date=civil_date,
            civil_time=civil_time if birth_time_known else None,
            birth_time_known=birth_time_known,
            astrological_day=astrological_day,
            civil_day=civil_day,
            is_before_sunrise=is_before_sunrise,
            is_wednesday_night_rahu=is_wednesday_night_rahu,
            is_daytime_birth=is_daytime_birth,
        )

    def close(self) -> None:
        self._conn.close()


@lru_cache(maxsize=1)
def get_calendar_lookup() -> CalendarLookup:
    return CalendarLookup(SQLITE_DB_PATH)


@lru_cache(maxsize=1)
def load_thai_provinces() -> dict[str, dict]:
    with PROVINCES_JSON_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_province_coords(province_name: Optional[str]) -> tuple[str, float, float]:
    """
    Resolve Thai or English province name to (thai_name, lat, lng).
    Defaults to กรุงเทพมหานคร if omitted.
    """
    provinces = load_thai_provinces()
    if not province_name:
        bkk = provinces["กรุงเทพมหานคร"]
        return "กรุงเทพมหานคร", float(bkk["lat"]), float(bkk["lng"])

    cleaned = province_name.strip()
    # Common aliases
    aliases = {
        "กทม": "กรุงเทพมหานคร",
        "กทม.": "กรุงเทพมหานคร",
        "กรุงเทพ": "กรุงเทพมหานคร",
        "กรุงเทพฯ": "กรุงเทพมหานคร",
        "bangkok": "กรุงเทพมหานคร",
        "อยุธยา": "พระนครศรีอยุธยา",
        "โคราช": "นครราชสีมา",
    }
    if cleaned.lower() in aliases:
        cleaned = aliases[cleaned.lower()]
    elif cleaned in aliases:
        cleaned = aliases[cleaned]

    if cleaned in provinces:
        p = provinces[cleaned]
        return cleaned, float(p["lat"]), float(p["lng"])

    # Try English case-insensitive match
    low = cleaned.lower()
    for th_name, p in provinces.items():
        if p["en"].lower() == low:
            return th_name, float(p["lat"]), float(p["lng"])

    raise ValueError(f"Unknown Thai province: {province_name!r}")


if __name__ == "__main__":
    count = build_calendar_sqlite()
    print(f"Built {SQLITE_DB_PATH} with {count:,} daily records.")

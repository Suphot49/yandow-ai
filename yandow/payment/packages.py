"""Credit Top-up Packages & Service Pricing for YANDOW AI (ญาณดาว)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TopupPackage:
    code: str
    name_th: str
    amount_thb: float
    credits: int
    bonus_label: str


TOPUP_PACKAGES: dict[str, TopupPackage] = {
    "starter_49": TopupPackage(
        code="starter_49",
        name_th="Starter (เริ่มต้น)",
        amount_thb=49.0,
        credits=49,
        bonus_label="เริ่มต้นทดลอง",
    ),
    "popular_99": TopupPackage(
        code="popular_99",
        name_th="Popular (ยอดนิยม)",
        amount_thb=99.0,
        credits=105,
        bonus_label="โบนัส +6%",
    ),
    "deep_199": TopupPackage(
        code="deep_199",
        name_th="Deep Dive (คุ้มค่า)",
        amount_thb=199.0,
        credits=215,
        bonus_label="โบนัส +8%",
    ),
    "value_399": TopupPackage(
        code="value_399",
        name_th="Value (สายดูประจำ)",
        amount_thb=399.0,
        credits=450,
        bonus_label="โบนัส +12%",
    ),
}

SERVICE_CREDIT_COSTS: dict[str, int] = {
    "free_hook": 0,
    "quick_29": 29,
    "dream_29": 29,
    "good_day_29": 29,
    "profile_edit_29": 29,
    "deep_49": 49,
    "deep_49_followup": 0,
    "report_199": 199,
}


def get_package(code: str) -> TopupPackage:
    if code not in TOPUP_PACKAGES:
        raise ValueError(f"Unknown top-up package code: {code}")
    return TOPUP_PACKAGES[code]


def get_service_cost(service_type: str) -> int:
    if service_type not in SERVICE_CREDIT_COSTS:
        raise ValueError(f"Unknown service type: {service_type}")
    return SERVICE_CREDIT_COSTS[service_type]

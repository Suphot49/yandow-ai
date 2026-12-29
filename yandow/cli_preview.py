"""
CLI Preview Tool for YANDOW AI (ญาณดาว).

Lets you test the full 3-Astrology Engine + Cleanroom KB + Guardrails + Prompt
locally from the terminal (either `--dry-run` without API key, or live with
`GEMINI_API_KEY` set in environment).

Example:
  python -m yandow.cli_preview --date 2004-05-15 --province พระนครศรีอยุธยา --gender female --service deep_49 --question "ปีหน้าเรื่องการเรียนและงานจะเป็นอย่างไรครับ" --dry-run
"""

from __future__ import annotations

import argparse
import datetime
import os
import sys

from yandow.ai import GeminiService
from yandow.engine import BirthProfileInput, build_full_reading_context, build_natal_chart
from yandow.knowledge.guardrails import evaluate_user_input
from yandow.knowledge.prompts import build_reading_prompt


def main() -> int:
    parser = argparse.ArgumentParser(description="YANDOW AI (ญาณดาว) Local CLI Tester")
    parser.add_argument("--label", default="ดวงของฉัน", help="Profile label")
    parser.add_argument("--date", required=True, help="Birth date (YYYY-MM-DD, CE)")
    parser.add_argument("--time", default=None, help="Birth time (HH:MM, optional)")
    parser.add_argument("--gender", default=None, help="male / female")
    parser.add_argument("--province", default="กรุงเทพมหานคร", help="Thai province name")
    parser.add_argument(
        "--service",
        default="quick_29",
        choices=[
            "free_hook",
            "quick_29",
            "deep_49",
            "deep_49_followup",
            "dream_29",
            "good_day_29",
            "report_199",
        ],
    )
    parser.add_argument("--question", default=None, help="User question text")
    parser.add_argument("--dry-run", action="store_true", help="Print assembled prompt without calling Gemini API")
    args = parser.parse_args()

    b_date = datetime.date.fromisoformat(args.date)
    b_time = None
    b_time_known = False
    if args.time:
        hh, mm = [int(x) for x in args.time.split(":")[:2]]
        b_time = datetime.time(hh, mm)
        b_time_known = True

    profile = BirthProfileInput(
        label=args.label,
        birth_date=b_date,
        birth_time=b_time,
        birth_time_known=b_time_known,
        gender=args.gender,
        birth_province=args.province,
    )
    natal = build_natal_chart(profile)
    full_ctx = build_full_reading_context(
        natal,
        include_good_days=(args.service == "good_day_29"),
    )

    if args.service in ("quick_29", "deep_49", "deep_49_followup", "dream_29", "good_day_29"):
        guard = evaluate_user_input(args.question or "", service_type=args.service)
        if not guard.allowed:
            print(f"[GUARDRAIL BLOCKED: {guard.category} | Deduct credit: {guard.should_deduct_credit}]")
            print(guard.polite_response)
            return 0

    if args.dry_run or not os.getenv("GEMINI_API_KEY"):
        bundle = build_reading_prompt(full_ctx, args.service, user_question=args.question)
        approx_chars = len(bundle["system_instruction"]) + len(bundle["user_prompt"])
        print(f"=== DRY RUN ({args.service}) | Total Prompt Chars: {approx_chars:,} ===")
        print("\n--- SYSTEM INSTRUCTION ---\n")
        print(bundle["system_instruction"])
        print("\n--- USER PROMPT ---\n")
        print(bundle["user_prompt"])
        return 0

    svc = GeminiService()
    res = svc.generate_reading(full_ctx, args.service, user_question=args.question)
    print(f"=== LIVE GEMINI ({res.model_used} | in={res.tokens_in}, out={res.tokens_out}) ===\n")
    print(res.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

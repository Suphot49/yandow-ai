"""
Profile-Scoped 2-Layer Long-Term Memory Updater for YANDOW AI (ญาณดาว).

Maintains a compact Rolling Client Context Summary (~150–250 Thai words)
per `profile_id` so follow-up consultations months later remain deeply
personalized without bloating LLM input tokens.
"""

from __future__ import annotations

import datetime
from typing import Optional

from yandow.ai.gemini_service import GeminiService
from yandow.knowledge.prompts import build_memory_update_prompt

MAX_SUMMARY_CHARS = 1200


def _fallback_append_summary(
    existing_summary: Optional[str],
    latest_user_question: str,
    interaction_date: str,
) -> str:
    """Deterministic fallback if LLM summarization is unavailable."""
    snippet = latest_user_question.strip().replace("\n", " ")[:140]
    new_line = f"- [{interaction_date}] ปรึกษาเรื่อง: {snippet}"
    lines = [
        line.strip()
        for line in (existing_summary or "").splitlines()
        if line.strip()
    ]
    lines.append(new_line)
    # Keep most recent 6 bullet points within char limit
    combined = "\n".join(lines[-6:])
    return combined[-MAX_SUMMARY_CHARS:]


def update_profile_memory(
    ai_service: Optional[GeminiService],
    profile_label: str,
    existing_summary: Optional[str],
    latest_user_question: str,
    latest_assistant_answer: str,
    interaction_date: Optional[str] = None,
) -> str:
    """
    Update a profile's Rolling Client Context Summary using Gemini Flash.
    Falls back cleanly to a compact bullet log if offline or API fails.
    """
    date_str = interaction_date or datetime.date.today().isoformat()

    if ai_service is None:
        return _fallback_append_summary(
            existing_summary, latest_user_question, date_str
        )

    prompt_bundle = build_memory_update_prompt(
        profile_label=profile_label,
        existing_summary=existing_summary,
        latest_user_question=latest_user_question,
        latest_assistant_answer=latest_assistant_answer,
        interaction_date=date_str,
    )

    try:
        model_name = ai_service.resolve_model_name("memory_update")
        updated_text, _, _ = ai_service.call_model(
            model_name=model_name,
            system_instruction=prompt_bundle["system_instruction"],
            user_prompt=prompt_bundle["user_prompt"],
            expect_json=False,
        )
        cleaned = updated_text.strip()
        if not cleaned:
            return _fallback_append_summary(
                existing_summary, latest_user_question, date_str
            )
        return cleaned[:MAX_SUMMARY_CHARS]
    except Exception:
        return _fallback_append_summary(
            existing_summary, latest_user_question, date_str
        )

"""
Gemini AI Service with Model Tiering & Pre-Deduction Guardrail Enforcement
for YANDOW AI (ญาณดาว).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from yandow.knowledge.guardrails import evaluate_user_input
from yandow.knowledge.prompts import build_reading_prompt

DEFAULT_FLASH_MODEL = os.getenv("YANDOW_MODEL_FLASH", "gemini-3.5-flash-lite")
DEFAULT_PRO_MODEL = os.getenv("YANDOW_MODEL_PRO", "gemini-3.6-flash")

# Cost-optimized Model Tiering per service
MODEL_TIER_BY_SERVICE: dict[str, str] = {
    "free_hook": "flash",
    "quick_29": "flash",
    "dream_29": "flash",
    "good_day_29": "flash",
    "memory_update": "flash",
    "deep_49": "pro",
    "deep_49_followup": "pro",
    "report_199": "pro",
}

FREE_TEXT_QUESTION_SERVICES: set[str] = {
    "quick_29",
    "deep_49",
    "deep_49_followup",
    "dream_29",
    "good_day_29",
}


@dataclass
class AIResponse:
    text: str
    model_used: str
    tokens_in: int
    tokens_out: int
    guardrail_blocked: bool = False
    guardrail_category: str = "ok"
    should_deduct_credit: bool = True
    parsed_json: Optional[dict[str, Any]] = None


class GeminiService:
    """
    Wrapper around Google GenAI SDK (`google-genai`) supporting:
      - Automatic Flash / Pro model tiering per service
      - Pre-deduction Safety Guardrail enforcement
      - Mandatory Profile Owner header check
      - Dependency-injectable `custom_caller` for unit testing & offline dry-runs
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        flash_model: str = DEFAULT_FLASH_MODEL,
        pro_model: str = DEFAULT_PRO_MODEL,
        custom_caller: Optional[
            Callable[[str, str, str, bool], tuple[str, int, int]]
        ] = None,
    ) -> None:
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.flash_model = flash_model
        self.pro_model = pro_model
        self._custom_caller = custom_caller
        self._client = None

    def resolve_model_name(self, service_type: str) -> str:
        tier = MODEL_TIER_BY_SERVICE.get(service_type, "flash")
        return self.pro_model if tier == "pro" else self.flash_model

    def _get_client(self):
        if self._client is None:
            if not self.api_key:
                raise RuntimeError(
                    "GEMINI_API_KEY is not set. Set GEMINI_API_KEY in environment "
                    "or pass `custom_caller` for offline testing."
                )
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=25_000,
                    retry_options=types.HttpRetryOptions(attempts=2),
                ),
            )
        return self._client

    def call_model(
        self,
        model_name: str,
        system_instruction: str,
        user_prompt: str,
        expect_json: bool = False,
    ) -> tuple[str, int, int]:
        """
        Invoke Gemini API (or custom_caller) and return (text, tokens_in, tokens_out).
        """
        if self._custom_caller is not None:
            return self._custom_caller(
                model_name, system_instruction, user_prompt, expect_json
            )

        from google.genai import types

        client = self._get_client()
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": 0.45 if expect_json else 0.65,
        }
        if expect_json:
            config_kwargs["response_mime_type"] = "application/json"

        response = client.models.generate_content(
            model=model_name,
            contents=user_prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )

        text = (response.text or "").strip()
        usage = getattr(response, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        return text, tokens_in, tokens_out

    def generate_reading(
        self,
        full_context: dict[str, Any],
        service_type: str,
        user_question: Optional[str] = None,
        client_context_summary: Optional[str] = None,
        recent_messages: Optional[list[dict[str, str]]] = None,
    ) -> AIResponse:
        """
        Full reading pipeline:
          1. Run pre-deduction Safety Guardrails on user_question
          2. Assemble grounded 3-system prompt + Cleanroom KB + 2-Layer Memory
          3. Call tiered Gemini model (Flash / Pro)
          4. Enforce mandatory Profile Owner Header / parse JSON for 199฿ report
        """
        soft_note = None
        if service_type in FREE_TEXT_QUESTION_SERVICES:
            # Allow empty question for good_day_29 (defaults to general good days check)
            q_text = user_question if user_question is not None else (
                "เช็กวันดีในช่วงนี้" if service_type == "good_day_29" else ""
            )
            guard = evaluate_user_input(q_text, service_type=service_type)
            if not guard.allowed:
                return AIResponse(
                    text=guard.polite_response or "",
                    model_used="guardrail",
                    tokens_in=0,
                    tokens_out=0,
                    guardrail_blocked=True,
                    guardrail_category=guard.category,
                    should_deduct_credit=False,
                )
            soft_note = guard.soft_guidance_note

        prompt_bundle = build_reading_prompt(
            full_context=full_context,
            service_type=service_type,
            user_question=user_question,
            client_context_summary=client_context_summary,
            recent_messages=recent_messages,
            soft_guidance_note=soft_note,
        )

        model_name = self.resolve_model_name(service_type)
        expect_json = service_type == "report_199"
        actual_model = model_name
        try:
            raw_text, tokens_in, tokens_out = self.call_model(
                model_name=model_name,
                system_instruction=prompt_bundle["system_instruction"],
                user_prompt=prompt_bundle["user_prompt"],
                expect_json=expect_json,
            )
        except Exception as exc:
            # Graceful fallback from Pro tier -> Flash tier on transient 503/504/429 spikes
            err_str = str(exc)
            is_transient = any(
                code in err_str
                for code in ("503", "504", "429", "UNAVAILABLE", "DEADLINE_EXCEEDED", "RESOURCE_EXHAUSTED")
            )
            if is_transient and model_name != self.flash_model:
                actual_model = self.flash_model
                raw_text, tokens_in, tokens_out = self.call_model(
                    model_name=self.flash_model,
                    system_instruction=prompt_bundle["system_instruction"],
                    user_prompt=prompt_bundle["user_prompt"],
                    expect_json=expect_json,
                )
            else:
                raise

        profile_label = full_context["profile_label"]
        parsed_json: Optional[dict[str, Any]] = None

        if expect_json:
            cleaned_json = re.sub(
                r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.DOTALL
            )
            parsed_json = json.loads(cleaned_json)
            expected_header = f"📌 ผลการวิเคราะห์สำหรับ: {profile_label}"
            if not str(parsed_json.get("header", "")).startswith("📌"):
                parsed_json["header"] = expected_header
            final_text = parsed_json.get("line_chat_teaser", expected_header)
        else:
            expected_prefix = f"📌 ผลการวิเคราะห์สำหรับ: {profile_label}"
            if expected_prefix not in raw_text.splitlines()[0:2]:
                final_text = f"{expected_prefix}\n\n{raw_text}"
            else:
                final_text = raw_text

        return AIResponse(
            text=final_text,
            model_used=actual_model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            guardrail_blocked=False,
            guardrail_category="ok",
            should_deduct_credit=True,
            parsed_json=parsed_json,
        )

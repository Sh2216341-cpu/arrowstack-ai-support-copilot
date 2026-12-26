"""Secure Google Gemini client wrapper using the official google-genai SDK.

Features:
- Loads GEMINI_API_KEY exclusively from server-side environment variables
- Validates structured JSON outputs with Pydantic schemas
- Automatic retries with backoff on transient errors or malformed JSON
- Accurate latency measurement in milliseconds
- Never returns fabricated fallback AI output when the API key is missing
"""

import json
import re
import time
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from backend.config import settings

T = TypeVar("T", bound=BaseModel)


class GeminiConfigurationError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or placeholder."""


class GeminiGenerationError(RuntimeError):
    """Raised when Gemini fails or returns invalid JSON after retries."""


def _extract_json_text(raw: str) -> str:
    """Strip accidental markdown fences or leading/trailing prose around a JSON object."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    # Fallback: locate outermost JSON object braces
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


class GeminiClient:
    """Reusable wrapper around google.genai.Client."""

    def __init__(self, model_name: str | None = None):
        self.model_name = (model_name or settings.GEMINI_MODEL).strip()

    def _get_client(self):
        api_key = settings.gemini_api_key
        if not api_key or api_key == "your_gemini_api_key_here" or len(api_key) < 15:
            raise GeminiConfigurationError(
                "GEMINI_API_KEY is not configured. Please copy .env.example to .env, "
                "set a valid Google AI Studio GEMINI_API_KEY, and restart (or retry)."
            )
        from google import genai  # imported lazily to keep startup lightweight

        return genai.Client(api_key=api_key)

    def test_connection(self) -> dict:
        """Perform a minimal health check against the Gemini API."""
        start = time.perf_counter()
        client = self._get_client()
        from google.genai import types

        resp = client.models.generate_content(
            model=self.model_name,
            contents='Respond with exact JSON: {"status": "ok"}',
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        return {
            "connected": True,
            "model": self.model_name,
            "latency_ms": latency_ms,
            "sample": (resp.text or "").strip()[:80],
        }

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: Type[T],
        temperature: float = 0.2,
        max_retries: int = 2,
    ) -> tuple[T, dict]:
        """Call Gemini and validate the response against a Pydantic schema.

        Returns:
            (validated_model, metadata_dict)
        """
        client = self._get_client()
        from google.genai import types

        overall_start = time.perf_counter()
        last_error: Exception | None = None
        prompt_to_send = user_prompt

        for attempt in range(max_retries + 1):
            try:
                config = types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    temperature=temperature,
                )
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=prompt_to_send,
                    config=config,
                )
                raw_text = (response.text or "").strip()
                if not raw_text:
                    raise ValueError("Empty response received from Gemini model.")

                json_str = _extract_json_text(raw_text)
                parsed_dict = json.loads(json_str)
                validated = schema.model_validate(parsed_dict)

                elapsed_ms = round((time.perf_counter() - overall_start) * 1000, 1)
                return validated, {
                    "model_name": self.model_name,
                    "generation_time_ms": elapsed_ms,
                    "attempts": attempt + 1,
                    "raw_json": json.dumps(validated.model_dump(), ensure_ascii=False),
                }

            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                if attempt < max_retries:
                    # Ask model to repair invalid structured JSON on retry
                    prompt_to_send = (
                        f"{user_prompt}\n\n"
                        f"PREVIOUS ATTEMPT FAILED JSON VALIDATION: {str(exc)[:400]}\n"
                        "Please return ONLY a strictly valid JSON object matching the exact schema."
                    )
                    time.sleep(0.5 * (attempt + 1))
                    continue
            except Exception as exc:
                last_error = exc
                err_msg = str(exc)
                # Don't waste retries on auth errors
                if any(k in err_msg.lower() for k in ("api_key_invalid", "401", "403", "permission denied", "invalid api key")):
                    raise GeminiGenerationError(
                        "Gemini API rejected the configured GEMINI_API_KEY. Please verify your key in .env."
                    ) from exc
                if attempt < max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue

        raise GeminiGenerationError(
            f"Gemini failed to produce a valid {schema.__name__} after {max_retries + 1} attempts: {last_error}"
        )

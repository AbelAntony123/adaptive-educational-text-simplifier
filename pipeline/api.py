"""Public backend entry point matching the Streamlit adapter contract."""

from __future__ import annotations

import time

from .config import get_settings
from .evaluation import calculate_metrics
from .llm_client import LLMError, generate_text, semantic_similarity
from .prompts import EMPTY_OUTPUT_FEEDBACK, PROMPT_VERSION, unchanged_output_feedback
from .verification import source_is_already_easy, verify

LEVELS = ("Beginner", "Intermediate", "Advanced")
STATUSES = ("PASS", "FAIL", "NOT RUN")

# Seconds to wait before retrying a temporary provider error (for example HTTP 503).
RETRY_PAUSES = (1.0, 2.0, 2.0, 2.0)
# RATE_LIMIT is not in this set: quick retries only use up more quota, so it has its own rule below.
TRANSIENT_CODES = {"API_TIMEOUT", "API_ERROR"}
# A per-minute quota (HTTP 429) is retried once, but only when Google asks for a short wait.
# A daily quota, or a long wait, is reported straight away.
MAX_QUOTA_RETRIES = 1
MAX_QUOTA_WAIT_SECONDS = 20.0
_sleep = time.sleep


def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _result(original: str, level: str, simplified: str = "", status: str = "NOT RUN", details=None, metrics=None, attempts=0, errors=None) -> dict:
    return {
        "original_text": original,
        "simplified_text": simplified,
        "level": level,
        "verification_status": status,
        "verification_details": details or [],
        "metrics": metrics or {
            "readability_score": None,
            "semantic_similarity": None,
            "word_count_original": None,
            "word_count_simplified": None,
        },
        "attempts": attempts,
        "errors": errors or [],
    }


def _overall_status(details: list[dict]) -> str:
    if any(item["status"] == "FAIL" for item in details):
        return "FAIL"
    if details and all(item["status"] == "PASS" for item in details):
        return "PASS"
    return "NOT RUN"


def _feedback(details: list[dict]) -> str:
    return "; ".join(f"{d['check']}: {d['explanation']}" for d in details if d["status"] == "FAIL")[:1500]


def simplify_text(original_text: str, level: str) -> dict:
    """Simplify text and return a complete result dictionary; expected errors do not escape."""
    text = original_text if isinstance(original_text, str) else ""
    level_value = level if isinstance(level, str) else ""
    settings = get_settings()
    if not isinstance(original_text, str) or not original_text.strip():
        return _result(text, level_value, errors=[_error("INVALID_INPUT", "Input text must be a non-empty string.")])
    if level_value not in LEVELS:
        return _result(text, level_value, errors=[_error("INVALID_LEVEL", "Level must be Beginner, Intermediate, or Advanced.")])
    if len(text) > settings.max_input_chars:
        return _result(text, level_value, errors=[_error("INPUT_TOO_LONG", f"Input exceeds the {settings.max_input_chars}-character limit.")])
    if not settings.api_key:
        return _result(text, level_value, errors=[_error("MISSING_API_KEY", "Set GEMINI_API_KEY in the environment to use the Gemini backend.")])

    best_text = ""
    best_details: list[dict] = []
    # Every generation request started, including retries of any kind. It is capped by
    # max_attempts (default 3: the first try plus at most two retries), and it is what the UI shows.
    attempts = 0
    quota_retries = 0
    errors: list[dict] = []
    invalid_outputs: list[dict] = []  # reported only if no usable text is ever produced
    retry_feedback = ""

    while attempts < settings.max_attempts:
        attempts += 1
        try:
            candidate = generate_text(text, level_value, retry_feedback).strip()
        except LLMError as exc:
            # A failure that is retried and then recovers is not reported; only the one we give up on is.
            has_budget = attempts < settings.max_attempts
            if has_budget and exc.code in TRANSIENT_CODES:
                _sleep(RETRY_PAUSES[min(attempts - 1, len(RETRY_PAUSES) - 1)])
                continue
            wait = getattr(exc, "retry_after", None)
            if (
                has_budget
                and exc.code == "RATE_LIMIT"
                and not getattr(exc, "daily", False)
                and wait is not None
                and wait <= MAX_QUOTA_WAIT_SECONDS
                and quota_retries < MAX_QUOTA_RETRIES
            ):
                _sleep(wait + 1)
                quota_retries += 1
                continue
            errors.append(_error(exc.code, exc.public_message))
            break
        unchanged = candidate == text.strip()
        # An unchanged text is a valid answer when the source already reads as easily as this level requires;
        # otherwise it is rejected and the retry says exactly what the level needs.
        if not candidate or (unchanged and not source_is_already_easy(text, level_value)):
            retry_feedback = unchanged_output_feedback(level_value) if candidate else EMPTY_OUTPUT_FEEDBACK
            invalid_outputs.append(_error("MODEL_OUTPUT_INVALID", "Gemini returned empty or unchanged text."))
            continue

        best_text = candidate
        best_details = verify(text, candidate, level=level_value)
        status = _overall_status(best_details)
        if status == "PASS":
            break
        if status == "NOT RUN":
            explanation = next(
                (item["explanation"] for item in best_details if item["status"] == "NOT RUN"),
                "The simplification was produced, but the factuality review did not complete.",
            )
            known_codes = {
                "API_TIMEOUT", "RATE_LIMIT", "API_ERROR", "API_AUTH_ERROR",
                "MISSING_API_KEY", "MODEL_OUTPUT_INVALID", "DEPENDENCY_MISSING",
                "METRIC_UNAVAILABLE",
            }
            code, separator, message = explanation.partition(": ")
            if not separator or code not in known_codes:
                code, message = "VERIFICATION_UNAVAILABLE", "The factuality review did not complete."
            errors.append(_error(code, message))
            break
        retry_feedback = _feedback(best_details)

    if not best_text:
        errors = invalid_outputs + errors
        if not errors:
            errors.append(_error("MODEL_OUTPUT_INVALID", "No usable simplification was produced."))
        return _result(text, level_value, attempts=attempts, errors=errors)

    status = _overall_status(best_details)
    if status == "FAIL":
        errors.append(_error("VERIFICATION_FAILED", "The best generated result did not pass every verification check."))
    try:
        metrics = calculate_metrics(text, best_text, semantic_similarity)
    except LLMError as exc:
        metrics = calculate_metrics(text, best_text)
        errors.append(_error(exc.code, exc.public_message))
    except Exception:
        metrics = calculate_metrics(text, best_text)
        errors.append(_error("METRIC_UNAVAILABLE", "Semantic similarity could not be computed."))
    # Reproducibility metadata stays in logs, not in the UI contract response.
    import logging

    logging.getLogger(__name__).info("result model=%s prompt_version=%s attempts=%d", settings.model, PROMPT_VERSION, attempts)
    return _result(text, level_value, best_text, status, best_details, metrics, attempts, errors)

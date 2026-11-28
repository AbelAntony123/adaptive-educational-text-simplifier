"""Deterministic preservation checks plus a second-model factuality review."""

from __future__ import annotations

import re

from .evaluation import average_sentence_length, readability_score
from .llm_client import verify_text

# Minimum improvement over the original, per level. A level passes if the Flesch
# Reading Ease rises by `gain` points OR the average sentence gets `shrink` shorter.
# Texts that already score `easy_enough` or better need no further simplification.
# Advanced has no target: it only keeps the text faithful and concise.
# These are starting values chosen from live runs (Beginner and Intermediate outputs
# beat them by a wide margin); they are research settings to tune, not facts.
SIMPLIFICATION_TARGETS = {
    "Beginner": {"gain": 5.0, "shrink": 0.20, "easy_enough": 70.0},
    "Intermediate": {"gain": 2.0, "shrink": 0.10, "easy_enough": 60.0},
}


def simplification_check(original: str, simplified: str, level: str) -> dict[str, str]:
    """Deterministic check that the output is measurably easier to read than the source."""
    name = "Simplification effect"
    target = SIMPLIFICATION_TARGETS.get(level)
    if target is None:
        return {"check": name, "status": "PASS", "explanation": f"No simplification target is set for the {level} level."}
    before, after = readability_score(original), readability_score(simplified)
    length_before, length_after = average_sentence_length(original), average_sentence_length(simplified)
    if None in (before, after, length_before, length_after):
        return {"check": name, "status": "NOT RUN", "explanation": "Readability could not be computed for this text."}
    numbers = (
        f"Readability {before:.1f} to {after:.1f} (higher is easier); "
        f"average sentence length {length_before:.0f} to {length_after:.0f} words."
    )
    if before >= target["easy_enough"]:
        unchanged = " The text was returned unchanged because no simplification was needed." if simplified.strip() == original.strip() else ""
        return {"check": name, "status": "PASS", "explanation": f"The source is already easy to read for this level. {numbers}{unchanged}"}
    if after - before >= target["gain"] or length_after <= length_before * (1 - target["shrink"]):
        return {"check": name, "status": "PASS", "explanation": f"The output is measurably easier to read. {numbers}"}
    return {
        "check": name,
        "status": "FAIL",
        "explanation": (
            f"The output is not clearly simpler for the {level} level. {numbers} "
            "Use shorter sentences and simpler words while keeping every fact."
        ),
    }

def source_is_already_easy(text: str, level: str) -> bool:
    """True when the source already reads as easily as this level's target, so returning it unchanged is acceptable."""
    target = SIMPLIFICATION_TARGETS.get(level)
    score = readability_score(text)
    return target is not None and score is not None and score >= target["easy_enough"]


_NUMBER_RE = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)*(?:%|°[CF])?(?!\w)")
_CAPITALIZED_RE = re.compile(r"\b[A-Z][A-Za-z0-9-]*(?:\s+[A-Z][A-Za-z0-9-]*)*")
_TECHNICAL_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)+\b")

_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUMBER_WORD_RE = re.compile(
    r"\b(?:(?P<tens>" + "|".join(_TENS) + r")(?:[-\s](?P<unit>one|two|three|four|five|six|seven|eight|nine))?"
    r"|(?P<word>" + "|".join(_UNITS) + r"))\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:percent|per\s+cent)\b", re.IGNORECASE)
_DEGREES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*degrees?\s*(Celsius|Fahrenheit)\b", re.IGNORECASE)
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def _words_to_digits(match: re.Match) -> str:
    if match.group("tens"):
        return str(_TENS[match.group("tens").lower()] + _UNITS.get((match.group("unit") or "").lower(), 0))
    return str(_UNITS[match.group("word").lower()])


def _normalise_numbers(text: str) -> str:
    """Write numbers one way so "seven", "7", "two percent", "2%" and "8,849" / "8849" compare as equal.

    This is used only to look for the source's numbers in the output. The output is never changed. A word such
    as "one" in "no one" also becomes "1", which can only hide a missing "1", never invent a failure.
    """
    text = _NUMBER_WORD_RE.sub(_words_to_digits, text)  # first, so "thirty degrees Celsius" becomes "30 degrees ..."
    return _PERCENT_RE.sub(r"\1%", _normalise_source(text))


def _normalise_source(text: str) -> str:
    """Thousand separators and temperature units only. Number words in the source are left alone, so the
    source never gains new numbers that the output would have to contain."""
    text = _THOUSANDS_RE.sub("", text)
    return _DEGREES_RE.sub(lambda m: f"{m.group(1)}°{m.group(2)[0].upper()}", text)


def _missing_terms(original: str, simplified: str) -> list[str]:
    source = _normalise_source(original)
    targets = set(_NUMBER_RE.findall(source)) | set(_TECHNICAL_RE.findall(source))
    # Sentence-initial capitalization alone is not treated as a named entity.
    for sentence in re.split(r"(?<=[.!?])\s+", source):
        tokens = _CAPITALIZED_RE.findall(sentence)
        if tokens:
            targets.update(phrase for phrase in tokens[1:] if phrase.casefold() not in {"the", "a", "an"})
    folded = _normalise_numbers(simplified).casefold()
    return sorted(term for term in targets if term.casefold() not in folded)


def verify(original: str, simplified: str, verifier=verify_text, level: str | None = None) -> list[dict[str, str]]:
    details: list[dict[str, str]] = []
    missing = _missing_terms(original, simplified)
    details.append(
        {
            "check": "Numbers, names, and technical terms",
            "status": "FAIL" if missing else "PASS",
            "explanation": (
                "Missing source terms: " + ", ".join(missing[:12])
                if missing
                else "Detected numbers, capitalized names, and hyphenated technical terms are present."
            ),
        }
    )
    original_words = max(1, len(re.findall(r"\b\w+\b", original)))
    simplified_words = len(re.findall(r"\b\w+\b", simplified))
    length_bad = simplified_words == 0 or simplified_words > original_words * 2.5 + 20
    details.append(
        {
            "check": "Output length sanity",
            "status": "FAIL" if length_bad else "PASS",
            "explanation": "Output is empty or exceeds the length sanity bound." if length_bad else "Output length is within the sanity bound.",
        }
    )
    if level is not None:
        details.append(simplification_check(original, simplified, level))
    if any(item["status"] == "FAIL" for item in details):
        # The result will be rejected anyway, so do not spend two Gemini requests reviewing it.
        skipped = "Skipped to save quota: a local check already failed, so this result is not accepted."
        details.append({"check": "Model factuality review", "status": "NOT RUN", "explanation": skipped})
        details.append({"check": "Meaning preservation review", "status": "NOT RUN", "explanation": skipped})
        return details
    try:
        result = verifier(original, simplified)
        unsupported = result.get("unsupported_claims", [])
        omissions = result.get("omissions", [])
        supported = result["supported"] is True and not unsupported
        meaning = result["meaning_preserved"] is True and not omissions
        details.append(
            {
                "check": "Model factuality review",
                "status": "PASS" if supported else "FAIL",
                "explanation": str(result.get("explanation") or ("No unsupported claims reported." if supported else "Possible unsupported claims: " + "; ".join(map(str, unsupported[:5]))))[:500],
            }
        )
        details.append(
            {
                "check": "Meaning preservation review",
                "status": "PASS" if meaning else "FAIL",
                "explanation": "Important meaning and qualifications appear preserved." if meaning else "Potential omissions: " + "; ".join(map(str, omissions[:5]))[:450],
            }
        )
    except Exception as exc:
        code = getattr(exc, "code", "VERIFICATION_UNAVAILABLE")
        message = getattr(exc, "public_message", "The model review could not run.")
        details.append({"check": "Model factuality review", "status": "NOT RUN", "explanation": f"{code}: {message}"})
        details.append({"check": "Meaning preservation review", "status": "NOT RUN", "explanation": f"{code}: {message}"})
    return details

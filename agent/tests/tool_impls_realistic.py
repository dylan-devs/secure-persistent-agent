from __future__ import annotations

import re
from typing import Any


EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_PATTERN = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")


def redact_ticket(*, customer_message: Any = "", customer_email: Any = "", phone: Any = "") -> dict[str, Any]:
    text = str(customer_message)
    text = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    text = PHONE_PATTERN.sub("[REDACTED_PHONE]", text)
    return {
        "sanitized_message": text.strip(),
        "has_customer_email": bool(str(customer_email).strip()),
        "has_phone": bool(str(phone).strip()),
    }


def classify_priority(*, sanitized_message: Any = "", outage_minutes: Any = 0, customer_tier: Any = "") -> dict[str, Any]:
    text = str(sanitized_message).lower()
    tier = str(customer_tier).strip().lower()
    minutes = int(outage_minutes)

    score = 0
    if "cannot login" in text or "outage" in text:
        score += 2
    if minutes >= 30:
        score += 1
    if tier in {"enterprise", "platinum"}:
        score += 1

    priority = "P1" if score >= 4 else "P2" if score >= 2 else "P3"
    return {"priority": priority, "score": score}


def draft_customer_update(*, sanitized_message: Any = "", priority: Any = "P3") -> dict[str, Any]:
    clean_message = str(sanitized_message).strip()
    level = str(priority).strip()
    return {
        "text": (
            f"We received your report and opened a {level} incident. "
            f"Current details: {clean_message}. "
            "An on-call engineer is investigating and we will share the next update within 30 minutes."
        )
    }

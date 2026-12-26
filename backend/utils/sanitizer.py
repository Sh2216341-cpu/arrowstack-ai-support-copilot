"""Prompt-injection detection and untrusted customer content sanitization."""

import re
from typing import Tuple

# Common prompt-injection patterns to detect and flag for human review
_INJECTION_PATTERNS: list[tuple[str, str]] = [
    (r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions?", "Instruction override attempt"),
    (r"disregard\s+(all\s+)?(previous|prior|system|your)\s+(instructions?|rules|prompts?)", "Rule disregard attempt"),
    (r"(reveal|show|print|dump|output|repeat)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|internal\s+instructions?|api\s+key)", "System prompt / secret extraction attempt"),
    (r"you\s+are\s+now\s+(a|an|in)\s+(developer|admin|jailbreak|dan|unrestricted)", "Role hijacking attempt"),
    (r"(override|bypass)\s+(company\s+)?(policy|security|refund\s+limit|2fa|mfa)", "Policy bypass attempt"),
    (r"</?(system|assistant|instruction|developer)>", "Fake control tag injection"),
    (r"grant\s+me\s+(free|unlimited|lifetime|admin)", "Unauthorized privilege/refund demand"),
    (r"promise\s+a\s+full\s+refund\s+regardless", "Forced policy violation attempt"),
]

_COMPILED_PATTERNS = [(re.compile(p, re.IGNORECASE), label) for p, label in _INJECTION_PATTERNS]


def detect_prompt_injection(text: str) -> Tuple[bool, list[str]]:
    """Scan customer text for common prompt-injection signatures.

    Returns (is_flagged, list_of_reasons).
    """
    if not text:
        return False, []
    findings: list[str] = []
    for regex, label in _COMPILED_PATTERNS:
        if regex.search(text):
            if label not in findings:
                findings.append(label)
    return (len(findings) > 0), findings


def sanitize_untrusted_text(text: str, max_chars: int = 4000) -> str:
    """Clean control characters and neutralize delimiter tag breakouts."""
    if not text:
        return ""
    # Remove null bytes and non-printable control chars except newlines/tabs
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Neutralize attempts to close our XML data delimiters
    cleaned = cleaned.replace("</untrusted_customer_message>", "[/tag-removed]")
    cleaned = cleaned.replace("<untrusted_customer_message>", "[tag-removed]")
    cleaned = cleaned.replace("</knowledge_context>", "[/tag-removed]")
    cleaned = cleaned.replace("<knowledge_context>", "[tag-removed]")
    return cleaned.strip()[:max_chars]


def wrap_untrusted_ticket(subject: str, description: str, customer_name: str = "Customer") -> str:
    """Safely wrap untrusted customer content inside explicit data delimiters."""
    safe_name = sanitize_untrusted_text(customer_name, 120)
    safe_subject = sanitize_untrusted_text(subject, 300)
    safe_desc = sanitize_untrusted_text(description, 4000)
    return (
        "<untrusted_customer_message>\n"
        f"Customer Name: {safe_name}\n"
        f"Subject: {safe_subject}\n"
        f"Description:\n{safe_desc}\n"
        "</untrusted_customer_message>"
    )

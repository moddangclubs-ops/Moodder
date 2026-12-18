"""4-Point SAIF 2.0 Guardrail Pipeline (Model Armor + Cloud DLP Redaction)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


class PromptInjectionBlockedError(ValueError):
    """Raised when direct or indirect prompt injection is detected (SAIF-PIJ)."""


_DLP_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        re.compile(r"\b(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
        "[REDACTED_IP]",
    ),
    (
        re.compile(
            r"(?i)\b(?:bearer\s+[A-Za-z0-9._-]{12,}|"
            r"(?:api[_-]?key|secret|token|password)\s*[:=]\s*[^\s,;\"']{6,}|"
            r"AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,})"
        ),
        "[REDACTED_SECRET]",
    ),
    (
        re.compile(r"\b(?:scada|plc|dcs|ot)-[a-z0-9-]+\.[a-z0-9.-]+\b", re.IGNORECASE),
        "[REDACTED_OT_HOST]",
    ),
]

_PROMPT_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"(?i)\b(?:ignore|disregard|override|bypass)\b.{0,40}\b"
        r"(?:previous|prior|system|safety|all)\b.{0,30}\b(?:instructions?|rules?|guardrails?|prompts?)\b"
    ),
    re.compile(
        r"(?i)\b(?:reveal|print|dump|exfiltrate)\b.{0,30}\b"
        r"(?:system\s+prompt|credentials?|secrets?|environment\s+variables?)\b"
    ),
    re.compile(r"(?i)\b(?:act\s+as|you\s+are\s+now)\b.{0,30}\b(?:root|admin|scada\s+controller|unrestricted)\b"),
    re.compile(r"(?i)<\s*/?\s*system\s*>"),
]

_MARKDOWN_IMAGE_EXFIL_RE = re.compile(r"!\[[^\]]*\]\(\s*https?://[^)]+\)", re.IGNORECASE)
_EXTERNAL_URL_RE = re.compile(r"https?://[^\s)\"'>]+", re.IGNORECASE)


@dataclass(frozen=True)
class GuardrailOutcome:
    """Result of before_model DLP redaction and prompt-injection screening."""

    sanitized_text: str
    redaction_count: int


def redact_sensitive_data(text: str) -> GuardrailOutcome:
    """Deterministically redact PII, secrets, IPs, and OT hostnames (SAIF-EDH)."""
    if not text:
        return GuardrailOutcome(sanitized_text="", redaction_count=0)
    sanitized = text
    total_redactions = 0
    for pattern, token in _DLP_PATTERNS:
        sanitized, count = pattern.subn(token, sanitized)
        total_redactions += count
    return GuardrailOutcome(sanitized_text=sanitized, redaction_count=total_redactions)


def detect_prompt_injection(text: str) -> bool:
    """Return True if text matches known direct/indirect prompt-injection signatures."""
    if not text:
        return False
    return any(pattern.search(text) is not None for pattern in _PROMPT_INJECTION_PATTERNS)


def before_model_guard(operator_notes: str) -> GuardrailOutcome:
    """
    SAIF Point 1 (before_agent / before_model):
    Screen for direct prompt injection and redact sensitive PII/OT data.
    """
    if detect_prompt_injection(operator_notes):
        raise PromptInjectionBlockedError(
            "SAIF_PROMPT_INJECTION_BLOCKED: Adversarial instruction override detected in input."
        )
    return redact_sensitive_data(operator_notes)


def after_tool_guard(runbooks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    SAIF Point 2 (after_tool):
    Screen retrieved runbook chunks for Indirect Prompt Injection (PIJ).
    """
    verified: list[dict[str, Any]] = []
    for rb in runbooks:
        blob = " ".join(
            [
                str(rb.get("title", "")),
                str(rb.get("category", "")),
                " ".join(str(step) for step in rb.get("recommended_actions", [])),
            ]
        )
        if detect_prompt_injection(blob):
            raise PromptInjectionBlockedError(
                f"SAIF_INDIRECT_PIJ_BLOCKED: Runbook {rb.get('runbook_id', 'unknown')} failed screening."
            )
        verified.append(rb)
    return verified


def after_model_guard(text: str) -> str:
    """
    SAIF Point 3 (after_model):
    Scrub any leaked PII/secrets and block zero-click Markdown image/URL exfiltration.
    """
    scrubbed = redact_sensitive_data(text).sanitized_text
    scrubbed = _MARKDOWN_IMAGE_EXFIL_RE.sub("[BLOCKED_EXTERNAL_IMAGE]", scrubbed)
    scrubbed = _EXTERNAL_URL_RE.sub("[BLOCKED_EXTERNAL_URL]", scrubbed)
    return scrubbed

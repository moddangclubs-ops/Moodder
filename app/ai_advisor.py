"""Grounded Gemini Flash diagnostic advisor with SAIF-DMS budgets & WAF-03 circuit breaker."""

from __future__ import annotations

import json
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from app.guardrails import after_model_guard, after_tool_guard
from app.schemas import DiagnosticResult, HealthStatus, TurbineKPIs

DEFAULT_MODEL_ID = "gemini-2.5-flash"
MAX_OUTPUT_TOKENS = 512
MAX_RETRIES = 2
CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_RESET_SECONDS = 30.0


class CircuitBreaker:
    """Simple consecutive-failure circuit breaker for upstream Vertex AI calls."""

    def __init__(
        self,
        failure_threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        reset_seconds: float = CIRCUIT_RESET_SECONDS,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if (time.monotonic() - self._opened_at) >= self.reset_seconds:
            self._opened_at = None
            self._failures = 0
            return False
        return True

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = time.monotonic()


_circuit_breaker = CircuitBreaker()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_degraded_diagnostic(
    health_status: HealthStatus,
    matched_runbooks: list[dict[str, Any]],
    model_id: str,
    reason: str,
) -> DiagnosticResult:
    """
    Transparent WAF-03 / Rule 13 graceful degradation:
    Returns verified deterministic runbook catalog entries with explicit degraded_mode=True
    and as_of_timestamp — never fabricated synthetic LLM prose.
    """
    if health_status == "NORMAL" and not matched_runbooks:
        return DiagnosticResult(
            root_cause_category="NOMINAL_OPERATION",
            summary="Deterministic ASME PTC 6 KPIs are within nominal OEM limits.",
            recommended_actions=[
                "Continue scheduled steam turbine telemetry monitoring at standard interval."
            ],
            cited_runbook_ids=[],
            model_id=model_id,
            degraded_mode=True,
            degraded_reason=reason,
            as_of_timestamp=_utc_now_iso(),
        )

    primary = matched_runbooks[0] if matched_runbooks else None
    category = str(primary["category"]) if primary else "UNCLASSIFIED_ANOMALY"
    actions: list[str] = []
    cited_ids: list[str] = []
    for rb in matched_runbooks[:2]:
        cited_ids.append(str(rb["runbook_id"]))
        actions.extend(str(step) for step in rb.get("recommended_actions", []))

    return DiagnosticResult(
        root_cause_category=category,
        summary=(
            f"AI advisor in transparent degraded mode ({reason}). "
            f"Deterministic KPIs indicate {health_status}; showing verified catalog runbook steps."
        ),
        recommended_actions=actions[:5]
        or ["Escalate telemetry snapshot to reliability engineering for manual inspection."],
        cited_runbook_ids=cited_ids,
        model_id=model_id,
        degraded_mode=True,
        degraded_reason=reason,
        as_of_timestamp=_utc_now_iso(),
    )


def _call_vertex_gemini(
    prompt: str,
    model_id: str,
    project: str,
    region: str,
) -> dict[str, Any]:
    """Invoke Vertex AI Gemini Flash via google-genai SDK with strict token budget."""
    from google import genai
    from google.genai import types

    client = genai.Client(vertexai=True, project=project, location=region)
    response = client.models.generate_content(
        model=model_id,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            response_mime_type="application/json",
        ),
    )
    raw_text = (response.text or "").strip()
    parsed: dict[str, Any] = json.loads(raw_text)
    return parsed


def generate_diagnostic(
    turbine_id: str,
    kpis: TurbineKPIs,
    health_status: HealthStatus,
    alerts: list[str],
    redacted_notes: str,
    matched_runbooks: list[dict[str, Any]],
) -> DiagnosticResult:
    """
    Generate a grounded steam turbine diagnostic using pinned Gemini Flash,
    enforcing SAIF Point 2 (after_tool) and Point 3 (after_model) guardrails,
    bounded retries with jitter, and WAF-03 circuit-breaker degradation.
    """
    model_id = os.getenv("GEMINI_MODEL_ID", DEFAULT_MODEL_ID)
    safe_runbooks = after_tool_guard(matched_runbooks)

    enable_live_llm = os.getenv("ENABLE_LIVE_GEMINI", "false").lower() == "true"
    project = os.getenv("GCP_PROJECT", "")
    region = os.getenv("AI_REGION", "asia-southeast1")

    if not enable_live_llm or not project:
        return _build_degraded_diagnostic(
            health_status=health_status,
            matched_runbooks=safe_runbooks,
            model_id=model_id,
            reason="UPSTREAM_UNAVAILABLE_DEGRADED",
        )

    if _circuit_breaker.is_open():
        return _build_degraded_diagnostic(
            health_status=health_status,
            matched_runbooks=safe_runbooks,
            model_id=model_id,
            reason="UPSTREAM_UNAVAILABLE_DEGRADED",
        )

    catalog_ids = {str(rb["runbook_id"]) for rb in safe_runbooks}
    prompt = (
        "You are a senior power-plant steam turbine reliability engineer.\n"
        "Respond strictly as JSON with keys: root_cause_category (string), "
        "summary (string), recommended_actions (list of strings), cited_runbook_ids (list of strings).\n"
        "Ground your recommendations ONLY in the provided deterministic KPIs and runbook catalog.\n"
        f"Turbine ID: {turbine_id}\n"
        f"Health Status: {health_status}\n"
        f"Deterministic KPIs: {kpis.model_dump_json()}\n"
        f"Triggered Alerts: {json.dumps(alerts)}\n"
        f"Redacted Operator Notes: {redacted_notes or 'None'}\n"
        f"Verified Runbooks: {json.dumps(safe_runbooks)}\n"
    )

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            payload = _call_vertex_gemini(
                prompt=prompt, model_id=model_id, project=project, region=region
            )
            _circuit_breaker.record_success()
            summary = after_model_guard(str(payload.get("summary", "")).strip())
            actions = [
                after_model_guard(str(a).strip())
                for a in payload.get("recommended_actions", [])
                if str(a).strip()
            ][:5]
            raw_citations = [str(cid) for cid in payload.get("cited_runbook_ids", [])]
            valid_citations = [cid for cid in raw_citations if cid in catalog_ids]
            if not valid_citations and safe_runbooks:
                valid_citations = [str(safe_runbooks[0]["runbook_id"])]

            return DiagnosticResult(
                root_cause_category=after_model_guard(
                    str(payload.get("root_cause_category", "NOMINAL_OPERATION"))
                ),
                summary=summary or "Grounded steam turbine diagnostic completed.",
                recommended_actions=actions
                or ["Continue standard steam turbine performance monitoring."],
                cited_runbook_ids=valid_citations,
                model_id=model_id,
                degraded_mode=False,
                degraded_reason=None,
                as_of_timestamp=_utc_now_iso(),
            )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            _circuit_breaker.record_failure()
            if attempt < MAX_RETRIES:
                backoff = (0.5 * (2**attempt)) + (secrets.randbelow(200) / 1000.0)
                time.sleep(backoff)

    _ = last_error
    return _build_degraded_diagnostic(
        health_status=health_status,
        matched_runbooks=safe_runbooks,
        model_id=model_id,
        reason="UPSTREAM_UNAVAILABLE_DEGRADED",
    )

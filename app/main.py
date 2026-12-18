"""FastAPI application for Steam Turbine Performance Evaluation & Monitoring."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.ai_advisor import generate_diagnostic
from app.catalog import load_catalog, match_runbooks
from app.guardrails import PromptInjectionBlockedError, before_model_guard
from app.schemas import (
    HistorySummaryResponse,
    TurbineEvaluationResponse,
    TurbineTelemetryRequest,
)
from app.store import EvaluationStore
from app.thermo import evaluate_thermodynamics

SERVICE_NAME = os.getenv("SERVICE_NAME", "svc-s04-runbook-ai")
SERVICE_VERSION = "1.0.0"

logger = logging.getLogger(SERVICE_NAME)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

app = FastAPI(
    title="Steam Turbine Performance Evaluation & Monitoring",
    version=SERVICE_VERSION,
    description="ASME PTC 6 deterministic KPI engine + SAIF 2.0 grounded Gemini diagnostics.",
)

evaluation_store = EvaluationStore()


def _log_json(severity: str, event: str, **fields: Any) -> None:
    """Emit DLP-safe structured JSON log line (WAF-01, SAIF-EDH)."""
    payload = {
        "severity": severity,
        "service": SERVICE_NAME,
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **fields,
    }
    logger.info(json.dumps(payload, sort_keys=True))


def verify_iap_header(
    x_goog_iap_jwt_assertion: str | None = Header(default=None),
) -> str:
    """
    Pattern 1B Direct Cloud Run IAP guard (WAF-02).
    Enforced when REQUIRE_IAP_JWT=true in Cloud Run; allows local test harness when false.
    """
    require_iap = os.getenv("REQUIRE_IAP_JWT", "false").lower() == "true"
    if not require_iap:
        return "local-verified-engineer"
    if not x_goog_iap_jwt_assertion or len(x_goog_iap_jwt_assertion.split(".")) != 3:
        raise HTTPException(
            status_code=401,
            detail="Missing or malformed x-goog-iap-jwt-assertion header (WAF-02 Pattern 1B).",
        )
    return "iap-authenticated-engineer"


@app.middleware("http")
async def request_observability_middleware(request: Request, call_next: Any) -> Any:
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    start = time.perf_counter()
    response = await call_next(request)
    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    response.headers["X-Request-Id"] = request_id
    _log_json(
        "INFO",
        "http_request",
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        latency_ms=latency_ms,
    )
    return response


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe (WAF-01)."""
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
    }


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    """Readiness probe verifying versioned runbook catalog is loaded (WAF-01)."""
    catalog = load_catalog()
    return {
        "status": "ready",
        "service": SERVICE_NAME,
        "catalog_version": catalog["catalog_version"],
        "runbook_count": len(catalog["runbooks"]),
    }


@app.get("/api/v1/turbine/thresholds")
def get_thresholds(_caller: str = Depends(verify_iap_header)) -> dict[str, Any]:
    """Return versioned ASME PTC 6 / ISO 10816-3 baselines and runbook index."""
    catalog = load_catalog()
    return {
        "catalog_version": catalog["catalog_version"],
        "standard": catalog["standard"],
        "baselines": catalog["baselines"],
        "runbook_count": len(catalog["runbooks"]),
    }


@app.post("/api/v1/turbine/evaluate", response_model=TurbineEvaluationResponse)
def evaluate_turbine(
    payload: TurbineTelemetryRequest,
    _caller: str = Depends(verify_iap_header),
) -> TurbineEvaluationResponse:
    """Evaluate steam turbine telemetry, enforce SAIF 2.0 guardrails, and return diagnostics."""
    try:
        guard_result = before_model_guard(payload.operator_notes)
    except PromptInjectionBlockedError as exc:
        _log_json(
            "WARNING",
            "saif_prompt_injection_blocked",
            turbine_id=payload.turbine_id,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    kpis, health_status, alerts, symptoms = evaluate_thermodynamics(payload)
    matched = match_runbooks(symptoms)

    try:
        diagnostic = generate_diagnostic(
            turbine_id=payload.turbine_id,
            kpis=kpis,
            health_status=health_status,
            alerts=alerts,
            redacted_notes=guard_result.sanitized_text,
            matched_runbooks=matched,
        )
    except PromptInjectionBlockedError as exc:
        _log_json(
            "WARNING",
            "saif_indirect_pij_blocked",
            turbine_id=payload.turbine_id,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = TurbineEvaluationResponse(
        evaluation_id=f"EVAL-{uuid.uuid4().hex[:10].upper()}",
        turbine_id=payload.turbine_id,
        evaluated_at=datetime.now(timezone.utc).isoformat(),
        kpis=kpis,
        health_status=health_status,
        triggered_alerts=alerts,
        redacted_notes=guard_result.sanitized_text,
        redaction_count=guard_result.redaction_count,
        diagnostic=diagnostic,
    )
    evaluation_store.add(result)

    _log_json(
        "INFO",
        "turbine_evaluated",
        evaluation_id=result.evaluation_id,
        turbine_id=result.turbine_id,
        health_status=result.health_status,
        redaction_count=result.redaction_count,
        degraded_mode=result.diagnostic.degraded_mode,
    )
    return result


@app.get("/api/v1/turbine/history", response_model=HistorySummaryResponse)
def get_history(_caller: str = Depends(verify_iap_header)) -> HistorySummaryResponse:
    """Return bounded DLP-redacted history and trend summary."""
    return evaluation_store.summary()


@app.get("/", response_class=HTMLResponse)
def dashboard_ui() -> str:
    """Dark-themed interactive Steam Turbine Performance Evaluation & Monitoring UI."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Steam Turbine Performance Evaluation &amp; Monitoring</title>
  <style>
    body { background:#020617; color:#e2e8f0; font-family:system-ui,sans-serif; margin:0; padding:24px; }
    .wrap { max-width:960px; margin:0 auto; }
    h1 { color:#f8fafc; font-size:22px; margin-bottom:4px; }
    .sub { color:#94a3b8; font-size:13px; margin-bottom:20px; }
    .card { background:#0f172a; border:1px solid #1e293b; border-radius:10px; padding:18px; margin-bottom:18px; }
    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; }
    label { display:block; font-size:12px; color:#94a3b8; margin-bottom:4px; }
    input, textarea {
      width:100%; background:#020617; color:#f8fafc; border:1px solid #334155;
      border-radius:6px; padding:8px; box-sizing:border-box;
    }
    button {
      background:#10b981; color:#020617; font-weight:700; border:none;
      border-radius:6px; padding:10px 18px; cursor:pointer; margin-top:12px;
    }
    pre {
      background:#020617; border:1px solid #1e293b; border-radius:6px;
      padding:12px; overflow:auto; font-size:12px; color:#38bdf8;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Steam Turbine Performance Evaluation &amp; Monitoring</h1>
    <div class="sub">Service: svc-s04-runbook-ai | ASME PTC 6 Deterministic KPIs + SAIF 2.0 Grounded Diagnostics</div>
    <div class="card">
      <div class="grid">
        <div><label>Turbine ID</label><input id="turbine_id" value="ST-UNIT-01" /></div>
        <div><label>Inlet Enthalpy h1 (kJ/kg)</label><input id="h1" type="number" step="0.1" value="3450" /></div>
        <div><label>Actual Exhaust h2 (kJ/kg)</label><input id="h2" type="number" step="0.1" value="2520" /></div>
        <div><label>Isentropic Exhaust h2s (kJ/kg)</label><input id="h2s" type="number" step="0.1" value="2350" /></div>
        <div><label>Feedwater Enthalpy hfw (kJ/kg)</label><input id="hfw" type="number" step="0.1" value="1050" /></div>
        <div><label>Steam Mass Flow (kg/s)</label><input id="flow" type="number" step="0.1" value="125" /></div>
        <div><label>Power Output (MW)</label><input id="mw" type="number" step="0.1" value="110" /></div>
        <div><label>Condenser Pressure (kPa)</label><input id="cond" type="number" step="0.1" value="8.5" /></div>
        <div><label>Bearing Vibration (mm/s RMS)</label><input id="vib" type="number" step="0.1" value="3.2" /></div>
        <div><label>Bearing Metal Temp (C)</label><input id="temp" type="number" step="0.1" value="84" /></div>
      </div>
      <div style="margin-top:12px">
        <label>Operator Notes (PII / OT credentials auto-redacted by SAIF 2.0 DLP)</label>
        <textarea id="notes" rows="2">Routine shift check: slight exhaust pressure rise noticed.</textarea>
      </div>
      <button onclick="runEval()">Evaluate Turbine Telemetry</button>
    </div>
    <div class="card">
      <label>Evaluation Result</label>
      <pre id="out">Submit telemetry above to compute ASME PTC 6 KPIs and grounded diagnostics.</pre>
    </div>
  </div>
  <script>
    async function runEval() {
      const payload = {
        turbine_id: document.getElementById('turbine_id').value,
        inlet_enthalpy_kj_kg: parseFloat(document.getElementById('h1').value),
        exhaust_enthalpy_actual_kj_kg: parseFloat(document.getElementById('h2').value),
        exhaust_enthalpy_isentropic_kj_kg: parseFloat(document.getElementById('h2s').value),
        feedwater_enthalpy_kj_kg: parseFloat(document.getElementById('hfw').value),
        steam_mass_flow_kg_s: parseFloat(document.getElementById('flow').value),
        power_output_mw: parseFloat(document.getElementById('mw').value),
        condenser_pressure_kpa: parseFloat(document.getElementById('cond').value),
        bearing_vibration_mm_s: parseFloat(document.getElementById('vib').value),
        bearing_temp_c: parseFloat(document.getElementById('temp').value),
        operator_notes: document.getElementById('notes').value
      };
      const res = await fetch('/api/v1/turbine/evaluate', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
      });
      document.getElementById('out').textContent = JSON.stringify(await res.json(), null, 2);
    }
  </script>
</body>
</html>"""

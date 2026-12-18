---
spec_id: SPEC-20261218-STEAM-TURBINE-MONITORING
repo: moddangclubs-ops/Moodder
spec_kind: feature_spec
workload_type: hybrid
lifecycle_status: PROPOSED
owner_id: owner-s04
owner_email: group-demo-04@pantana.altostrat.com
gate1_proposal_id: GATE1-S04-STEAM-TURBINE-20261218
services:
  - svc-s04-runbook-ai
apis:
  - api_id: api-s04-turbine-evaluate
    service_id: svc-s04-runbook-ai
    method: POST
    path: /api/v1/turbine/evaluate
  - api_id: api-s04-turbine-thresholds
    service_id: svc-s04-runbook-ai
    method: GET
    path: /api/v1/turbine/thresholds
  - api_id: api-s04-turbine-history
    service_id: svc-s04-runbook-ai
    method: GET
    path: /api/v1/turbine/history
  - api_id: api-s04-health
    service_id: svc-s04-runbook-ai
    method: GET
    path: /health
  - api_id: api-s04-healthz
    service_id: svc-s04-runbook-ai
    method: GET
    path: /healthz
calls_apis: []
depends_on: []
adrs:
  - ADR-01-PATTERN-1B-IAP
  - ADR-02-DETERMINISTIC-THERMO-SPLIT
  - ADR-03-STATELESS-CATALOG-V1
  - ADR-04-NONPROD-SCALE-TO-ZERO
requirements:
  - WAF-01
  - WAF-02
  - WAF-03
  - WAF-04
  - WAF-05
  - WAF-06
  - SAIF-PIJ
  - SAIF-EDH
  - SAIF-RAC
  - SAIF-MST
  - SAIF-DMS
  - GOV-R13
policy_source: SPANNER_LIVE
---

# SPEC-20261218-STEAM-TURBINE-MONITORING — Steam Turbine Performance Evaluation & Monitoring

## Document Control

| Field | Value |
| :--- | :--- |
| **Spec ID** | `SPEC-20261218-STEAM-TURBINE-MONITORING` |
| **Service Name** | `svc-s04-runbook-ai` |
| **Repository** | `moddangclubs-ops/Moodder` |
| **Workload Type** | `Hybrid` (`cloud_run` FastAPI UI/API + Vertex AI Gemini Flash) |
| **Status** | `Implemented & Verified` (Awaiting `GATE_2_OPERATION`) |
| **Author / Owner** | `group-demo-04@pantana.altostrat.com` (`owner-s04`) |
| **Created Date** | `2026-12-18` |
| **Target GCP Project / Region** | `ai-sdlc-demo-517710` / `asia-southeast1` (`nonprod`, `standard`) |
| **Approved Gate 1 Proposal** | `GATE1-S04-STEAM-TURBINE-20261218` (Gate 2A: `GATE2A-S04-STEAM-TURBINE-20261218`) |
| **Policy Source** | Live Cloud Spanner `SdlcGraph` (`WAF-01`..`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-MST`, `SAIF-DMS`, `GOV-R13`) |

---

## 1. Executive Summary & Goals

`svc-s04-runbook-ai` provides an internal **Steam Turbine Performance Evaluation & Monitoring** web dashboard and REST API for power-plant reliability and operations engineers.

### 1.1 Functional Goals
1. **Deterministic Thermodynamic Evaluation (`POST /api/v1/turbine/evaluate`):** Compute ASME PTC 6–aligned KPIs from submitted steam turbine telemetry:
   - **Isentropic Efficiency (`%`):** $\eta_{is} = \frac{h_1 - h_{2,\text{actual}}}{h_1 - h_{2,\text{isentropic}}} \times 100$
   - **Gross Heat Rate (`kJ/kWh`):** $\text{HR} = \frac{\dot{m} \cdot (h_1 - h_{fw}) \cdot 3600}{P_{\text{MW}} \cdot 1000}$
   - **Thermal Efficiency (`%`):** $\eta_{th} = \frac{3600}{\text{HR}} \times 100$
   - **Condenser Backpressure Deviation (`kPa`):** $\Delta P_{\text{cond}} = P_{\text{exhaust}} - P_{\text{design\_exhaust}}$
   - **Mechanical Health Checks:** Bearing vibration (`mm/s RMS`) and bearing metal temperature (`°C`) vs. ISO 10816 / OEM limits.
   - **Overall Health Status:** Deterministic classification into `NORMAL`, `DEGRADED`, `WARNING`, or `CRITICAL`.
2. **SAIF 2.0 PII & Sensitive OT Data Redaction (`SAIF-EDH`, `SAIF-PIJ`):** Redact operator emails, phone numbers, IPv4 addresses, API keys/tokens, and sensitive OT asset hostnames from operator notes before LLM submission, telemetry history storage, or structured logging; block direct and indirect prompt injection.
3. **Grounded AI Root-Cause Diagnostic & Maintenance Runbooks:** Invoke pinned Vertex AI Gemini Flash (`asia-southeast1`) with redacted operator notes, deterministic KPI summary, and top-matched entries from a versioned Steam Turbine Runbook Catalog (`data/turbine_runbooks.json`) to produce cited diagnostic hypotheses and recommended maintenance steps.
4. **Baseline Thresholds & Monitoring Feed (`GET /api/v1/turbine/thresholds`, `GET /api/v1/turbine/history`):** Expose OEM/ASME reference thresholds and a bounded in-memory ring buffer of recent DLP-redacted evaluations plus efficiency trend deltas, rendered in a lightweight dark-themed web UI (`GET /`).

### 1.2 Non-Goals (v1)
- Direct closed-loop OT/SCADA turbine control or governor actuation (strictly read-only advisory to prevent physical rogue actions per `SAIF-RAC`).
- Multi-year historian persistence in v1 (bounded stateless ring buffer in v1; BigQuery/Firestore time-series upgrade documented for v2).

---

## 2. System Architecture & Data Contracts

Reference diagrams: [steam-turbine-monitoring-architecture.md](../../docs/steam-turbine-monitoring-architecture.md) and [steam-turbine-monitoring-architecture.html](../../docs/steam-turbine-monitoring-architecture.html).

### 2.1 Component Layout
- `app/main.py`: FastAPI application, Pattern 1B IAP JWT verifier middleware, `/health`, `/healthz`, `/`, and `/api/v1/turbine/*` routes.
- `app/schemas.py`: Strict Pydantic v2 request/response models with physical domain bounds (e.g., positive mass flow, valid enthalpy ordering `h1 > h2_isentropic`, non-negative vibration).
- `app/thermo.py`: Pure deterministic ASME PTC 6 thermodynamic KPI calculator and threshold evaluator.
- `app/guardrails.py`: 4-point SAIF 2.0 guardrail pipeline (`before_agent`/`before_model` DLP redaction & prompt-injection detection, `after_tool` indirect PIJ screening of runbook chunks, `after_model` output DLP scrub & URL/Markdown exfiltration filter).
- `app/catalog.py` & `data/turbine_runbooks.json`: Read-only versioned OEM baseline thresholds and diagnostic maintenance runbooks (Blade Fouling/Scaling, Condenser Vacuum Loss, Gland Seal Steam Leakage, Bearing Vibration/Lubrication Anomaly, Control Valve Throttling Loss).
- `app/ai_advisor.py`: Pinned Gemini Flash client (`google-genai` / Vertex AI `asia-southeast1`) with bounded execution budgets (`SAIF-DMS`), exponential backoff + jitter, circuit breaker, and transparent `degraded_mode: true` fallback (`WAF-03`, `GOV-R13`).
- `app/store.py`: Thread-safe bounded ring buffer (`maxlen=100`) storing DLP-redacted evaluation summaries for `GET /api/v1/turbine/history`.

### 2.2 API Contracts

#### `POST /api/v1/turbine/evaluate`
- **Request (`TurbineTelemetryRequest`):**
  - `turbine_id: str` (e.g. `"ST-UNIT-01"`)
  - `inlet_enthalpy_kj_kg: float` (e.g. `3450.0`, bounds `2000.0..4200.0`)
  - `exhaust_enthalpy_actual_kj_kg: float` (e.g. `2520.0`, bounds `1500.0..3800.0`)
  - `exhaust_enthalpy_isentropic_kj_kg: float` (e.g. `2350.0`, bounds `1400.0..3700.0`, must be `< inlet_enthalpy_kj_kg`)
  - `feedwater_enthalpy_kj_kg: float` (e.g. `1050.0`, bounds `100.0..2000.0`)
  - `steam_mass_flow_kg_s: float` (bounds `> 0.0`, `<= 2000.0`)
  - `power_output_mw: float` (bounds `> 0.0`, `<= 2000.0`)
  - `condenser_pressure_kpa: float` (bounds `1.0..100.0`)
  - `bearing_vibration_mm_s: float` (bounds `0.0..50.0`)
  - `bearing_temp_c: float` (bounds `10.0..180.0`)
  - `operator_notes: str` (optional, max `2000` chars)
- **Response (`TurbineEvaluationResponse`):**
  - `evaluation_id`, `turbine_id`, `evaluated_at` (ISO-8601 UTC)
  - `kpis`: `isentropic_efficiency_pct`, `gross_heat_rate_kj_kwh`, `thermal_efficiency_pct`, `condenser_backpressure_delta_kpa`, `bearing_vibration_mm_s`, `bearing_temp_c`
  - `health_status`: `NORMAL | DEGRADED | WARNING | CRITICAL`
  - `triggered_alerts: list[str]`
  - `redacted_notes: str`, `redaction_count: int`
  - `diagnostic`: `root_cause_category`, `summary`, `recommended_actions: list[str]`, `cited_runbook_ids: list[str]`, `model_id`, `degraded_mode: bool`, `degraded_reason: str | None`, `as_of_timestamp`

---

## 3. Security, Privacy & Compliance (WAF Pillar 2 & SAIF 2.0)

- **Zero-Trust Ingress (`WAF-02`):** Deployed to Cloud Run with `--no-allow-unauthenticated` and Direct Cloud Run IAP (`--iap`, Pattern 1B). Backend validates `x-goog-iap-jwt-assertion` when `REQUIRE_IAP_JWT=true` (enabled in Cloud Run; configurable for local unit tests). Zero public IAM bindings.
- **4-Point SAIF 2.0 Guardrails (`SAIF-PIJ`, `SAIF-EDH`):**
  1. `before_agent` / `before_model`: Regex + structured Cloud DLP–compatible redaction of emails (`[REDACTED_EMAIL]`), phones (`[REDACTED_PHONE]`), IPv4 (`[REDACTED_IP]`), bearer/API secrets (`[REDACTED_SECRET]`), and OT hostnames (`[REDACTED_OT_HOST]`); prompt-injection screening rejects adversarial override attempts with HTTP `400` (`SAIF_PROMPT_INJECTION_BLOCKED`).
  2. `after_tool`: Screens all retrieved runbook catalog snippets for indirect prompt-injection directives before prompt assembly.
  3. `after_model`: Re-runs DLP scrubbing on LLM output and strips any unapproved external URLs / Markdown image exfiltration payloads (`![...](http...)`).
  4. **DLP-Safe Live Evals:** Evaluation fixtures under `evals/` use 100% synthetic turbine telemetry and synthetic PII strings to prove redaction works without touching real plant data.
- **Anti-Confused-Deputy & Execution Budgets (`SAIF-RAC`, `SAIF-DMS`):** Read-only advisory service with zero OT mutation tools; hard caps on `operator_notes` length (`2000` chars), max output tokens (`512`), max LLM timeout (`12s`), and max retries (`2`).
- **Supply Chain (`SAIF-MST`):** Cloud Build `VERIFIED` SLSA L3, SHA-256 digest-pinned Artifact Registry image, Artifact Analysis CVE scan, and CodeMender SAST check in `cloudbuild.yaml`.

---

## 4. Resiliency, Reliability & Graceful Degradation (WAF Pillar 3 & Rule 13)

- **Reliability Targets (`WAF-03`):** Nonprod SLO `99.5%` availability (prod target `99.9%` regional multi-zone), RTO `< 15 min`, RPO `0` (stateless).
- **Resilience Mechanisms:**
  - Vertex AI calls wrapped with `12s` timeout, max `2` retries with exponential backoff + jitter (`0.5s`, `1.5s`), and a consecutive-failure circuit breaker (`3` failures opens for `30s`).
  - **Graceful Degradation (`WAF-03`, `GOV-R13`):** When Vertex AI is unavailable or credentials are absent in isolated environments, the deterministic thermodynamic KPIs, threshold alerts, and catalog-matched runbook IDs still compute accurately, and `diagnostic.degraded_mode` is set to `true` with `degraded_reason: "UPSTREAM_UNAVAILABLE_DEGRADED"` and `as_of_timestamp` — **never fabricating synthetic LLM prose**.
- **Rule 13 Compliance (`GOV-R13`):** Any failing unit test, Hypothesis PBT, or AI eval triggers a full 4-Step RCA with stakeholder `ask_question` before code edits.

---

## 5. Observability, Monitoring & SLOs (WAF Pillar 1)

- **Dual Health Probes (`WAF-01`):** `GET /health` (service metadata & version) and `GET /healthz` (readiness verification that runbook catalog is loaded and valid).
- **Structured JSON Logging & OpenTelemetry:** Every request emits single-line JSON logs (`severity`, `request_id`, `path`, `status_code`, `latency_ms`, `turbine_id`, `health_status`, `degraded_mode`, `redaction_count`) with **zero raw operator notes or unredacted PII** logged.
- **SLIs & Alerts:** Track request availability (`2xx/total`), p95 evaluation latency (`< 2.5s`), `degraded_mode` ratio, and `SAIF_PROMPT_INJECTION_BLOCKED` count.

---

## 6. Performance Optimization, Cost & Sustainability (WAF Pillars 4, 5 & 6)

- **Single-Region Co-Location (`WAF-05`):** Cloud Run, Artifact Registry, and Vertex AI Gemini Flash co-located in `asia-southeast1`. Runbook catalog loaded once at startup (`< 10ms` deterministic KPI compute). Startup CPU Boost enabled.
- **Cost & FinOps (`WAF-04`):** `min-instances=0` in `nonprod` (`$0` idle), Pattern 1B Direct IAP (no ALB hourly charge in nonprod), pinned Gemini Flash (`gemini-2.5-flash`) for low token cost, mandatory resource labels (`env=nonprod`, `service=svc-s04-runbook-ai`).
- **Sustainability (`WAF-06`):** Smallest viable model routing (Flash), scale-to-zero idle compute, bounded in-memory ring buffer (`maxlen=100`, zero dark data).

---

## 7. Architectural Decision Records (ADRs)

| ADR ID | Decision | Trade-Off & Rationale |
| :--- | :--- | :--- |
| `ADR-01-PATTERN-1B-IAP` | Use Pattern 1B Direct Cloud Run IAP (`--iap`) for `nonprod` | Eliminates ALB hourly idle cost (`WAF-04`) while maintaining Zero-Trust auth (`WAF-02`); Pattern 1A (ALB + Cloud Armor + IAP) is required for external/Tier-1 `prod`. |
| `ADR-02-DETERMINISTIC-THERMO-SPLIT` | Separate deterministic ASME PTC 6 thermodynamic math from Gemini Flash diagnostics | Eliminates LLM arithmetic hallucination (`HAL`, `GOV-R13`) and enables transparent degraded mode (`WAF-03`) when Vertex AI is unreachable. |
| `ADR-03-STATELESS-CATALOG-V1` | Store OEM baselines & runbooks in versioned read-only JSON (`data/turbine_runbooks.json`) | Keeps v1 stateless, zero-cost, and Git-auditable against data poisoning (`DP`); v2 can add Firestore/BigQuery historian without breaking API contracts. |
| `ADR-04-NONPROD-SCALE-TO-ZERO` | Configure `min-instances=0` + Startup CPU Boost + pinned Gemini Flash in `nonprod` | Balances cold-start latency (`WAF-05`) with `$0` idle cost (`WAF-04`) and minimal carbon footprint (`WAF-06`). |

---

## 8. Failure Mode & Effect Analysis (FMEA)

| Failure Mode | Impact | Detection | Mitigation |
| :--- | :--- | :--- | :--- |
| Vertex AI 429 / 503 / timeout | AI diagnostic summary unavailable | Circuit breaker + `degraded_mode` metric | Bounded retries with jitter; return accurate deterministic KPIs + `degraded_mode: true` (`UPSTREAM_UNAVAILABLE_DEGRADED`) (`WAF-03`). |
| Operator pastes credentials / PII in notes | Data leakage to LLM or logs (`EDH`) | `redaction_count` log metric + unit/PBT tests | `before_model` DLP redaction before LLM & storage; `after_model` output scrub (`SAIF-EDH`). |
| Direct or indirect prompt injection in notes/catalog | Unauthorized LLM behavior (`PIJ`) | `SAIF_PROMPT_INJECTION_BLOCKED` log event | `before_model` + `after_tool` injection filters return HTTP `400` (`SAIF-PIJ`). |
| Physically invalid telemetry (e.g., `h2_is >= h1` or `power <= 0`) | Division by zero or nonsensical efficiency | Pydantic v2 validation + Hypothesis PBT | Strict input validation returning HTTP `422` with clear physical constraint message. |

---

## 9. Step-by-Step Implementation Plan & Test Matrix

| Step | Component / Files | Deterministic Unit Tests (`pytest`) | Property-Based Tests (`hypothesis`) | Live / DLP-Safe AI Evals (`evals/run_eval.py`) |
| :--- | :--- | :--- | :--- | :--- |
| **Step 1** | `pyproject.toml`, `app/schemas.py`, `data/turbine_runbooks.json`, `app/catalog.py` | Schema validation, physical bounds rejection (`422`), catalog integrity & unique IDs | Random valid/invalid enthalpy & power combinations never cause `ZeroDivisionError` or unhandled exceptions | N/A (data contract foundation) |
| **Step 2** | `app/thermo.py` | Exact ASME PTC 6 calculations for normal, fouled-blade, high-backpressure, and critical-vibration fixtures | Monotonicity & invariants: `0 < thermal_eff <= 100`, higher heat rate strictly lowers thermal efficiency, critical vibration always yields `CRITICAL` | N/A (deterministic physics) |
| **Step 3** | `app/guardrails.py` | Redaction of emails, phones, IPs, secrets, OT hostnames; blocking of direct & indirect PIJ; Markdown image URL stripping | Any generated text containing synthetic email/IP/secret tokens is guaranteed absent after `before_model` redaction | Adversarial PIJ + PII leakage eval cases (100% block & 0% leakage) |
| **Step 4** | `app/ai_advisor.py`, `app/store.py`, `app/main.py`, `Dockerfile` | FastAPI `TestClient` tests for `/health`, `/healthz`, `/`, `/api/v1/turbine/thresholds`, `/evaluate`, `/history`, IAP JWT enforcement, and circuit-breaker degraded mode | Arbitrary valid telemetry payloads always return valid `TurbineEvaluationResponse` with bounded ring-buffer size `<= 100` | End-to-end eval suite (`evals/run_eval.py`) verifying severity accuracy, runbook citation grounding, DLP redaction, and PIJ defense |

---

## 10. Plan Progress Tracking

Tracked continuously in [specs/plan/PROGRESS_REPORT_20261218.md](../plan/PROGRESS_REPORT_20261218.md).

| Phase / Step | Status | Evidence / Gate |
| :--- | :--- | :--- |
| Phase 0 — Workspace Init & `cloudbuild.yaml` | `DONE` | Branch `feat/s04-runbook-ai-v1`, `specs/` + `docs/` scaffolded |
| Phase 1 — Inception & `GATE_1_INCEPTION` | `DONE` | `GATE1-S04-STEAM-TURBINE-20261218` (`APPROVED`) |
| Phase 2 (Steps 2.1–2.3) — 10-Section SDD & `GATE_2A_PRE_CODE` | `DONE` | `GATE2A-S04-STEAM-TURBINE-20261218` (`APPROVED`), `ADR-469009` |
| Phase 2 (Step 2.4) — Implementation (Steps 1–4) | `DONE` | `app/`, `data/turbine_runbooks.json`, `Dockerfile`, `ruff` & `mypy` clean |
| Phase 2 (Step 2.5) — Mechanical Test/Eval Evidence & `GATE_2_OPERATION` | `IN_PROGRESS` | `15/15` pytest (Unit + Hypothesis PBT), `4/4` DLP-safe evals (`artifacts/pytest-junit.xml`, `artifacts/eval_report.json`) |
| Phase 3 — PR Merge, Cloud Build Deploy & Speed-1 Spanner Sync | `PENDING` | `cloudbuild.yaml` + live `/healthz` smoke test |

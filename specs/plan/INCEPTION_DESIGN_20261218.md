---
spec_id: INCEPTION-20261218-STEAM-TURBINE-MONITORING
repo: moddangclubs-ops/Moodder
spec_kind: inception_plan
workload_type: hybrid
lifecycle_status: PROPOSED
owner_id: owner-s04
owner_email: group-demo-04@pantana.altostrat.com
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

# Phase 1 Inception Design — Steam Turbine Performance Evaluation & Monitoring (`svc-s04-runbook-ai`)

## 1. Executive Summary & Business Objective
Build an internal **Steam Turbine Performance Evaluation & Monitoring** web application and REST API (`svc-s04-runbook-ai`) deployed to Google Cloud Run (`ai-sdlc-demo-517710`, `asia-southeast1`). Plant and reliability engineers submit steam turbine operating telemetry and operator notes to receive:
1. **Deterministic ASME PTC 6–aligned Thermodynamic KPIs:** Isentropic efficiency (`%`), gross heat rate (`kJ/kWh`), thermal efficiency (`%`), condenser backpressure deviation (`kPa`), bearing vibration/temperature limit checks, and health classification (`NORMAL` | `DEGRADED` | `WARNING` | `CRITICAL`).
2. **SAIF 2.0 PII/OT Redaction & Prompt Injection Protection:** Bidirectional redaction of operator PII, credentials, IP addresses, and sensitive OT hostnames before LLM invocation or logging (`SAIF-EDH`, `SAIF-PIJ`).
3. **Grounded AI Root-Cause Diagnostics & Maintenance Runbooks:** Pinned Gemini Flash synthesizes actionable maintenance recommendations strictly grounded in a versioned Steam Turbine Runbook Catalog.

## 2. Live Cloud Spanner Policy & Blast-Radius Verification
- **Governing Policies Retrieved:** `12` active baseline policies from Cloud Spanner `SdlcGraph` (`WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-MST`, `SAIF-DMS`, `GOV-R13`).
- **Blast-Radius Analysis (`analyze_blast_radius` on `svc-s04-runbook-ai`):** `impacted_count: 0` (clean Greenfield namespace).

## 3. Confirmed Architectural Decisions
- **Mode & Workload Type:** Greenfield — Hybrid AI Workload (`cloud_run` FastAPI UI/API + Vertex AI Gemini Flash).
- **Zero-Trust Ingress (`WAF-02`):** Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, backend `x-goog-iap-jwt-assertion` verification; zero public IAM). Pattern 1A (ALB + Cloud Armor + IAP) documented for `prod`.
- **Knowledge & Baseline Store:** Versioned read-only JSON/YAML Steam Turbine OEM Baseline & Maintenance Runbook Catalog for stateless v1; Cloud Firestore / BigQuery time-series upgrade path for v2.
- **Scaling, Latency & Sustainability (`WAF-04`, `WAF-05`, `WAF-06`):** Single-region co-location in `asia-southeast1`, `min-instances=0` in `nonprod`, Startup CPU Boost, pinned Gemini Flash model routing, and bounded execution budgets (`SAIF-DMS`).
- **Graceful Degradation (`WAF-03`, `GOV-R13`):** On transient Vertex AI failure after bounded retries + circuit breaking, deterministic thermodynamic KPI calculations still return accurately while AI diagnostics report explicit `degraded_mode: true` with `as_of_timestamp` (zero synthetic fake data).

## 4. Phase 1 Companion Deliverables
- **Architecture Markdown:** [docs/steam-turbine-monitoring-architecture.md](../../docs/steam-turbine-monitoring-architecture.md)
- **Interactive Dark-Themed SVG/HTML Diagram:** [docs/steam-turbine-monitoring-architecture.html](../../docs/steam-turbine-monitoring-architecture.html)
- **WAF & SAIF 2.0 Architecture Review:** [docs/waf-saif-review_20261218.md](../../docs/waf-saif-review_20261218.md)

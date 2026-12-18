# Steam Turbine Performance Evaluation & Monitoring — System Architecture

> **Service:** `svc-s04-runbook-ai` | **Project:** `ai-sdlc-demo-517710` | **Region:** `asia-southeast1` | **Workload:** Hybrid AI (`cloud_run` + Vertex AI Gemini)  
> **Interactive Standalone Diagram:** [steam-turbine-monitoring-architecture.html](./steam-turbine-monitoring-architecture.html)  
> **WAF & SAIF Review:** [waf-saif-review_20261218.md](./waf-saif-review_20261218.md)

## 1. Architecture Overview

`svc-s04-runbook-ai` is an internal **Steam Turbine Performance Evaluation & Monitoring** platform built as a **Greenfield Hybrid AI Workload** on Google Cloud Run (`asia-southeast1`). It pairs a **deterministic thermodynamic KPI engine** (ASME PTC 6–aligned isentropic efficiency, heat rate, thermal efficiency, and condenser backpressure deviation) with a **SAIF 2.0–guarded Gemini Flash diagnostic assistant** grounded against a versioned Steam Turbine Runbook Catalog.

```mermaid
flowchart LR
    ENG["Plant / Reliability Engineer<br/>(Google Workspace SSO)"] -->|"HTTPS + Google OIDC"| IAP["Direct Cloud Run IAP<br/>(Pattern 1B, --iap)<br/>No allUsers (WAF-02)"]
    IAP -->|"x-goog-iap-jwt-assertion"| API["Cloud Run: svc-s04-runbook-ai<br/>FastAPI UI & REST API<br/>(/health, /healthz, /api/v1/turbine/*)"]

    subgraph CR["Google Cloud Run Boundary (asia-southeast1, min-instances=0 nonprod)"]
        API --> GUARD1["SAIF Guardrail Layer<br/>1. before_agent / before_model<br/>Model Armor + Cloud DLP Redaction"]
        API --> THERMO["Deterministic Thermodynamic Engine<br/>Isentropic Eff, Heat Rate, Thermal Eff,<br/>Backpressure & Vibration Thresholds"]
        GUARD1 --> AI["Gemini Diagnostic Orchestrator<br/>Pinned Gemini Flash + Execution Budget<br/>(SAIF-DMS, WAF-05/06)"]
        THERMO --> AI
        CAT["Versioned Steam Turbine<br/>Runbook & Baseline Catalog<br/>(Read-Only JSON/YAML)"] -->|"2. after_tool Indirect PIJ Screen"| AI
        AI -->|"3. after_model DLP + URL Scrub"| API
    end

    AI -->|"Vertex AI Private/Regional API"| GEMINI["Vertex AI Gemini Flash<br/>(Pinned Model, asia-southeast1)<br/>Provisioned Throughput + PayGo Spillover"]
    API --> OBS["Cloud Logging + Cloud Trace (OTel)<br/>+ Cloud Monitoring SLO Burn-Rate Alerts"]

    subgraph CICD["Governed CI/CD & Governance Plane"]
        CB["Cloud Build (SLSA L3, VERIFIED)<br/>Unit + Hypothesis PBT + AI Evals<br/>+ CodeMender SAST + CVE Scan"] --> AR["Artifact Registry<br/>(SHA-256 Digest Pinned)"]
        CB --> HITL["HITL Policy Gate<br/>(Cryptographic SHA-256 Verify)"]
        CB --> SYNC["Speed-1 Spanner Sync<br/>POST /v1/specs/sync -> SdlcGraph"]
    end
```

## 2. Runtime & Security Boundaries

| Boundary | Component | Governance & Policy Alignment |
| :--- | :--- | :--- |
| **Zero-Trust Ingress (`WAF-02`)** | Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`) + backend `x-goog-iap-jwt-assertion` JWT verification | Pattern 1B chosen for `$0` idle nonprod internal workforce cost; ADR documents Pattern 1A (ALB + Cloud Armor + IAP) promotion path for `prod`. Zero `allUsers`. |
| **Deterministic Computation (`GOV-R13`)** | Thermodynamic KPI & Threshold Engine (Python/FastAPI) | All thermodynamic equations (isentropic efficiency, heat rate, thermal efficiency, backpressure delta, bearing vibration/temp limits) run deterministically — zero LLM math hallucination, zero synthetic fallback records. |
| **4-Point SAIF 2.0 Guardrails (`SAIF-PIJ`, `SAIF-EDH`)** | `before_agent` / `before_model` (Model Armor + Cloud DLP redaction), `after_tool` (Indirect PIJ screening of runbook chunks), `after_model` (DLP output scrub + URL allowlist) | Protects OT/plant identifiers, operator PII, and credentials before prompts reach Gemini or logs; defends against direct and indirect prompt injection. |
| **AI Reasoning & Budgets (`SAIF-DMS`, `WAF-04/05/06`)** | Pinned Gemini Flash in `asia-southeast1` | Single-region co-location (`asia-southeast1`), hard step/token/timeout ceilings, circuit breaker + bounded exponential backoff with jitter, returning typed `503 UPSTREAM_UNAVAILABLE_DEGRADED` on transient Vertex AI outage while still preserving deterministic KPI math (`WAF-03`). |
| **Observability & Supply Chain (`WAF-01`, `SAIF-MST`)** | `/health`, `/healthz`, OpenTelemetry JSON logs, Cloud Build `VERIFIED` SLSA L3, Artifact Analysis CVE scan, Speed-1 Spanner `SdlcGraph` sync | Full CI/CD automation via `cloudbuild.yaml` with cryptographic HITL gate verification. |

## 3. Core API Surface (v1)

| Method & Path | Purpose | Auth & Guardrails |
| :--- | :--- | :--- |
| `POST /api/v1/turbine/evaluate` | Ingest steam turbine telemetry + operator notes, compute deterministic KPIs & anomaly severity, run DLP/Model Armor + Gemini Flash grounded diagnostics | Pattern 1B IAP JWT + 4-Point SAIF callbacks |
| `GET /api/v1/turbine/thresholds` | Return versioned OEM/ASME baseline curves, efficiency limits, and vibration/backpressure thresholds | Pattern 1B IAP JWT (read-only) |
| `GET /api/v1/turbine/history` | Return recent bounded telemetry evaluations and efficiency trend summary | Pattern 1B IAP JWT (read-only, DLP-redacted) |
| `GET /health` & `GET /healthz` | Dual liveness and readiness probes for Cloud Run & Cloud Build post-deploy smoke test | Cloud Run health probe / OIDC smoke test |

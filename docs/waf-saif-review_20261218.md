# Google Cloud Well-Architected Framework (WAF) & SAIF 2.0 Architecture Review

- **Service:** `svc-s04-runbook-ai` (Steam Turbine Performance Evaluation & Monitoring)
- **Repository:** `moddangclubs-ops/Moodder`
- **GCP Project / Region:** `ai-sdlc-demo-517710` / `asia-southeast1` (`nonprod` / `standard`)
- **Review Date:** `2026-12-18`
- **Policy Source:** Live Cloud Spanner `SdlcGraph` (`query_governing_policies`, 12 baseline policies retrieved; `status: OK`)
- **Cited Policy IDs:** `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `WAF-05`, `WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-MST`, `SAIF-DMS`, `GOV-R13`

---

## 1. Google Cloud WAF — Six (6) Core Pillars Compliance

| Pillar | Policy ID | Architectural Controls for `svc-s04-runbook-ai` | Status |
| :--- | :--- | :--- | :--- |
| **1. Operational Excellence** | `WAF-01` | Automated Cloud Build CI/CD (`cloudbuild.yaml`, `VERIFIED`, `CLOUD_LOGGING_ONLY`), dual `/health` & `/healthz` probes, structured JSON OpenTelemetry logs (`trace`, `request_id`, `turbine_id` redacted), and post-deploy smoke test with automatic Cloud Run traffic rollback. | Compliant |
| **2. Security, Privacy & Compliance** | `WAF-02` | **Pattern 1B Direct Cloud Run IAP** (`--iap`, `--no-allow-unauthenticated`) + backend `x-goog-iap-jwt-assertion` verification; zero `allUsers` / `allAuthenticatedUsers`; dedicated least-privilege runtime SA; SHA-256 digest-pinned container images; Artifact Analysis CVE scan & CodeMender SAST gate. | Compliant |
| **3. Reliability** | `WAF-03`, `GOV-R13` | Target nonprod SLO `99.5%` (prod target `99.9%` regional multi-zone, RTO `<15m`, RPO `0` stateless). Bounded timeouts, retries with exponential backoff + jitter, circuit breaker on Vertex AI calls. On transient Gemini outage, deterministic thermodynamic KPI evaluation still succeeds and AI diagnostics return explicit `degraded_mode: true` + `as_of_timestamp` (or `503 UPSTREAM_UNAVAILABLE_DEGRADED`) — **zero synthetic fake recommendations**. | Compliant |
| **4. Cost Optimization** | `WAF-04` | Nonprod `min-instances=0` scale-to-zero (`$0` idle), Pattern 1B IAP (zero ALB hourly cost in nonprod), pinned Gemini Flash routing for cost-efficient diagnostic classification, mandatory GCP labels (`env=nonprod`, `service=svc-s04-runbook-ai`, `owner=group-demo-04`). | Compliant |
| **5. Performance Optimization** | `WAF-05` | Single-region co-location in `asia-southeast1` (Cloud Run + Vertex AI Gemini + Artifact Registry), Startup CPU Boost enabled, in-memory cached read-only runbook/threshold catalog (`<10ms` deterministic KPI compute; p95 end-to-end `<2.5s`). | Compliant |
| **6. Sustainability** | `WAF-06` | Smallest viable model routing (Gemini Flash), nonprod scale-to-zero idle compute, stateless bounded memory (zero dark-data accumulation; 90-day TTL policy documented for future BigQuery/Firestore telemetry export). | Compliant |

---

## 2. Cross-Pillar Architectural Trade-Offs (ADR Summary)

1. **ADR-01 — Pattern 1B Direct IAP (Nonprod) vs. Pattern 1A ALB + Cloud Armor + IAP (Prod):** Adopted Pattern 1B for internal workforce nonprod (`$0` idle cost, zero LB overhead) with compensating backend IAP JWT verification and application-level request rate/size caps; Pattern 1A is mandatory before external/Tier-1 `prod` promotion.
2. **ADR-02 — Deterministic Thermodynamic Engine + Grounded LLM Split:** Thermodynamic equations (isentropic efficiency, heat rate, thermal efficiency, backpressure delta) are strictly deterministic Python math; Gemini Flash is scoped solely to grounded root-cause classification and runbook synthesis (`GOV-R13`).
3. **ADR-03 — Versioned Stateless Runbook Catalog (v1) vs. Managed DB:** v1 uses a Git-versioned, read-only JSON/YAML steam turbine baseline & runbook catalog for zero-setup stateless Cloud Run deployment; Firestore/BigQuery time-series storage is the documented v2 evolution path.
4. **ADR-04 — Reliability vs. Cost:** Regional multi-zone Cloud Run with `min-instances=0` in `nonprod` and graceful degraded mode rather than active-active multi-region.

---

## 3. Google SAIF & SAIF 2.0 — 4-Point Guardrails & 15-Risk Mitigation

### 3.1 Four-Point Inline AI Guardrails (`SAIF-PIJ`, `SAIF-EDH`)
1. **`before_agent` / `before_model`:** Redact operator PII, plant IP addresses, credentials, and OT hostnames (Cloud DLP / deterministic tokenizer) and block direct prompt injection / jailbreak attempts (Model Armor policy checks) before prompts reach Gemini or logs.
2. **`after_tool`:** Screen retrieved steam turbine runbook chunks for **Indirect Prompt Injection (`PIJ`)** before injecting them into the Gemini reasoning context.
3. **`after_model`:** Scrub any leaked sensitive tokens and enforce strict URL/Markdown allowlisting to prevent zero-click exfiltration (`![leak](https://...)`).
4. **DLP-Safe Live Evals:** Run `evals/run_eval.py` strictly against synthetic steam turbine telemetry fixtures with zero real plant credentials or PII.

### 3.2 Standardized 15-Risk SAIF Checklist
- **Data Layer (`DP`, `UTD`, `EDH`):** Read-only Git-reviewed runbook catalog prevents poisoning (`DP`); zero user data used for model training (`UTD`); bidirectional DLP redaction before LLM/logging mitigates `EDH` (`SAIF-EDH`).
- **Infrastructure Layer (`MST`, `DMS`, `TML`, `INF`):** SLSA L3 `VERIFIED` Cloud Build, SHA-256 image digests, Artifact Analysis CVE scan, CodeMender SAST (`SAIF-MST`); hard max input size, token ceilings, and timeout budgets prevent `DMS` (`SAIF-DMS`); least-privilege runtime SA & Pattern 1B IAP prevent unauthorized access (`TML`, `INF`).
- **Model Layer (`ME`, `MI`, `ADV`, `HAL`):** Pinned Gemini Flash version; deterministic thermodynamic engine eliminates math hallucination (`HAL`); structured JSON schema validation + catalog citation grounding constrains output.
- **Application Layer (`PIJ`, `IMO`, `RAC`, `SDD`):** 4-point Model Armor/DLP callbacks defend `PIJ`, `IMO`, `SDD`; read-only v1 diagnostic assistant with zero OT/SCADA control actuation eliminates physical rogue actions (`RAC`, `SAIF-RAC`), and all production/spec changes require externalized HITL sign-off.

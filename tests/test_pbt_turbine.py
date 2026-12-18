"""Generative Property-Based Tests (Hypothesis) for thermodynamic & SAIF invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.guardrails import before_model_guard
from app.schemas import TurbineTelemetryRequest
from app.store import EvaluationStore
from app.thermo import evaluate_thermodynamics


@st.composite
def valid_turbine_telemetry(draw: st.DrawFn) -> TurbineTelemetryRequest:
    h1 = draw(st.floats(min_value=2800.0, max_value=3800.0, allow_nan=False, allow_infinity=False))
    h2s = draw(
        st.floats(min_value=1800.0, max_value=h1 - 200.0, allow_nan=False, allow_infinity=False)
    )
    h2a = draw(st.floats(min_value=h2s, max_value=h1 - 10.0, allow_nan=False, allow_infinity=False))
    hfw = draw(st.floats(min_value=200.0, max_value=1500.0, allow_nan=False, allow_infinity=False))
    flow = draw(st.floats(min_value=10.0, max_value=500.0, allow_nan=False, allow_infinity=False))
    power = draw(st.floats(min_value=10.0, max_value=600.0, allow_nan=False, allow_infinity=False))
    cond = draw(st.floats(min_value=3.0, max_value=30.0, allow_nan=False, allow_infinity=False))
    vib = draw(st.floats(min_value=0.0, max_value=15.0, allow_nan=False, allow_infinity=False))
    temp = draw(st.floats(min_value=40.0, max_value=140.0, allow_nan=False, allow_infinity=False))

    return TurbineTelemetryRequest(
        turbine_id="ST-PBT-01",
        inlet_enthalpy_kj_kg=h1,
        exhaust_enthalpy_actual_kj_kg=h2a,
        exhaust_enthalpy_isentropic_kj_kg=h2s,
        feedwater_enthalpy_kj_kg=hfw,
        steam_mass_flow_kg_s=flow,
        power_output_mw=power,
        condenser_pressure_kpa=cond,
        bearing_vibration_mm_s=vib,
        bearing_temp_c=temp,
    )


@settings(max_examples=60)
@given(req=valid_turbine_telemetry())
def test_pbt_thermodynamic_bounds_and_critical_vibration_invariant(
    req: TurbineTelemetryRequest,
) -> None:
    kpis, status, _alerts, _symptoms = evaluate_thermodynamics(req)
    assert 0.0 < kpis.isentropic_efficiency_pct <= 100.0
    assert kpis.gross_heat_rate_kj_kwh > 0.0
    assert kpis.thermal_efficiency_pct > 0.0
    if req.bearing_vibration_mm_s >= 7.1 or req.bearing_temp_c >= 110.0:
        assert status == "CRITICAL"


@settings(max_examples=40)
@given(
    user=st.from_regex(r"[a-z]{3,10}", fullmatch=True),
    domain=st.from_regex(r"[a-z]{3,8}\.(?:com|org|net)", fullmatch=True),
    octets=st.tuples(
        st.integers(1, 223),
        st.integers(0, 254),
        st.integers(0, 254),
        st.integers(1, 254),
    ),
)
def test_pbt_dlp_redaction_never_leaks_email_or_ip(
    user: str,
    domain: str,
    octets: tuple[int, int, int, int],
) -> None:
    email = f"{user}@{domain}"
    ip = ".".join(str(o) for o in octets)
    text = f"Turbine check by {email} from sensor gateway {ip}"
    outcome = before_model_guard(text)
    assert email not in outcome.sanitized_text
    assert ip not in outcome.sanitized_text
    assert outcome.redaction_count >= 2


@settings(max_examples=20)
@given(n_items=st.integers(min_value=1, max_value=150))
def test_pbt_evaluation_store_never_exceeds_capacity(n_items: int) -> None:
    from app.schemas import DiagnosticResult, TurbineEvaluationResponse, TurbineKPIs

    store = EvaluationStore(maxlen=100)
    sample = TurbineEvaluationResponse(
        evaluation_id="EVAL-PBT",
        turbine_id="ST-PBT-01",
        evaluated_at="2026-12-18T00:00:00+00:00",
        kpis=TurbineKPIs(
            isentropic_efficiency_pct=88.0,
            gross_heat_rate_kj_kwh=8500.0,
            thermal_efficiency_pct=42.35,
            condenser_backpressure_delta_kpa=0.0,
            bearing_vibration_mm_s=2.0,
            bearing_temp_c=75.0,
        ),
        health_status="NORMAL",
        triggered_alerts=[],
        redacted_notes="",
        redaction_count=0,
        diagnostic=DiagnosticResult(
            root_cause_category="NOMINAL_OPERATION",
            summary="Nominal.",
            recommended_actions=["Continue monitoring."],
            cited_runbook_ids=[],
            model_id="gemini-2.5-flash",
            degraded_mode=True,
            degraded_reason="UPSTREAM_UNAVAILABLE_DEGRADED",
            as_of_timestamp="2026-12-18T00:00:00+00:00",
        ),
    )
    for _ in range(n_items):
        store.add(sample)
    assert store.summary().count == min(n_items, 100)

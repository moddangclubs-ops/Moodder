"""Pydantic v2 data contracts for Steam Turbine Performance Evaluation & Monitoring."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

HealthStatus = Literal["NORMAL", "DEGRADED", "WARNING", "CRITICAL"]


class TurbineTelemetryRequest(BaseModel):
    """Input telemetry snapshot submitted by a plant/reliability engineer."""

    turbine_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    inlet_enthalpy_kj_kg: float = Field(..., ge=2000.0, le=4200.0)
    exhaust_enthalpy_actual_kj_kg: float = Field(..., ge=1500.0, le=3800.0)
    exhaust_enthalpy_isentropic_kj_kg: float = Field(..., ge=1400.0, le=3700.0)
    feedwater_enthalpy_kj_kg: float = Field(..., ge=100.0, le=2000.0)
    steam_mass_flow_kg_s: float = Field(..., gt=0.0, le=2000.0)
    power_output_mw: float = Field(..., gt=0.0, le=2000.0)
    condenser_pressure_kpa: float = Field(..., ge=1.0, le=100.0)
    bearing_vibration_mm_s: float = Field(..., ge=0.0, le=50.0)
    bearing_temp_c: float = Field(..., ge=10.0, le=180.0)
    operator_notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_thermodynamic_ordering(self) -> TurbineTelemetryRequest:
        if self.exhaust_enthalpy_isentropic_kj_kg >= self.inlet_enthalpy_kj_kg:
            raise ValueError(
                "exhaust_enthalpy_isentropic_kj_kg must be strictly less than inlet_enthalpy_kj_kg"
            )
        if self.exhaust_enthalpy_actual_kj_kg >= self.inlet_enthalpy_kj_kg:
            raise ValueError(
                "exhaust_enthalpy_actual_kj_kg must be strictly less than inlet_enthalpy_kj_kg"
            )
        if self.exhaust_enthalpy_actual_kj_kg < self.exhaust_enthalpy_isentropic_kj_kg:
            raise ValueError(
                "exhaust_enthalpy_actual_kj_kg cannot be less than "
                "exhaust_enthalpy_isentropic_kj_kg (violates 2nd Law of Thermodynamics)"
            )
        if self.feedwater_enthalpy_kj_kg >= self.inlet_enthalpy_kj_kg:
            raise ValueError(
                "feedwater_enthalpy_kj_kg must be strictly less than inlet_enthalpy_kj_kg"
            )
        return self


class TurbineKPIs(BaseModel):
    """Deterministic ASME PTC 6 thermodynamic & mechanical KPIs."""

    isentropic_efficiency_pct: float
    gross_heat_rate_kj_kwh: float
    thermal_efficiency_pct: float
    condenser_backpressure_delta_kpa: float
    bearing_vibration_mm_s: float
    bearing_temp_c: float


class DiagnosticResult(BaseModel):
    """Grounded AI diagnostic output with transparent degraded-mode metadata."""

    root_cause_category: str
    summary: str
    recommended_actions: list[str]
    cited_runbook_ids: list[str]
    model_id: str
    degraded_mode: bool
    degraded_reason: str | None = None
    as_of_timestamp: str


class TurbineEvaluationResponse(BaseModel):
    """Full response returned by POST /api/v1/turbine/evaluate."""

    evaluation_id: str
    turbine_id: str
    evaluated_at: str
    kpis: TurbineKPIs
    health_status: HealthStatus
    triggered_alerts: list[str]
    redacted_notes: str
    redaction_count: int
    diagnostic: DiagnosticResult


class HistorySummaryResponse(BaseModel):
    """Response returned by GET /api/v1/turbine/history."""

    count: int
    max_capacity: int
    avg_isentropic_efficiency_pct: float | None
    critical_count: int
    items: list[TurbineEvaluationResponse]

"""Pure deterministic ASME PTC 6 steam turbine thermodynamic KPI & alert engine."""

from __future__ import annotations

from app.catalog import get_baselines
from app.schemas import HealthStatus, TurbineKPIs, TurbineTelemetryRequest

_SEVERITY_ORDER: dict[HealthStatus, int] = {
    "NORMAL": 0,
    "DEGRADED": 1,
    "WARNING": 2,
    "CRITICAL": 3,
}


def _escalate(current: HealthStatus, candidate: HealthStatus) -> HealthStatus:
    return candidate if _SEVERITY_ORDER[candidate] > _SEVERITY_ORDER[current] else current


def evaluate_thermodynamics(
    req: TurbineTelemetryRequest,
    baselines: dict[str, float] | None = None,
) -> tuple[TurbineKPIs, HealthStatus, list[str], list[str]]:
    """
    Compute deterministic ASME PTC 6 thermodynamic KPIs, health status,
    human-readable alerts, and machine-readable symptom tags.
    """
    b = baselines or get_baselines()

    isentropic_drop = req.inlet_enthalpy_kj_kg - req.exhaust_enthalpy_isentropic_kj_kg
    actual_drop = req.inlet_enthalpy_kj_kg - req.exhaust_enthalpy_actual_kj_kg
    isentropic_eff_pct = round((actual_drop / isentropic_drop) * 100.0, 2)

    heat_input_kj_per_hr = (
        req.steam_mass_flow_kg_s * (req.inlet_enthalpy_kj_kg - req.feedwater_enthalpy_kj_kg) * 3600.0
    )
    power_kw = req.power_output_mw * 1000.0
    gross_heat_rate = round(heat_input_kj_per_hr / power_kw, 2)
    thermal_eff_pct = round((3600.0 / gross_heat_rate) * 100.0, 2)
    backpressure_delta = round(
        req.condenser_pressure_kpa - b["design_condenser_pressure_kpa"], 2
    )

    kpis = TurbineKPIs(
        isentropic_efficiency_pct=isentropic_eff_pct,
        gross_heat_rate_kj_kwh=gross_heat_rate,
        thermal_efficiency_pct=thermal_eff_pct,
        condenser_backpressure_delta_kpa=backpressure_delta,
        bearing_vibration_mm_s=round(req.bearing_vibration_mm_s, 2),
        bearing_temp_c=round(req.bearing_temp_c, 2),
    )

    status: HealthStatus = "NORMAL"
    alerts: list[str] = []
    symptoms: list[str] = []

    if isentropic_eff_pct < b["critical_isentropic_efficiency_pct"]:
        status = _escalate(status, "CRITICAL")
        alerts.append(
            f"CRITICAL: Isentropic efficiency {isentropic_eff_pct}% below "
            f"{b['critical_isentropic_efficiency_pct']}% limit"
        )
        symptoms.append("isentropic_efficiency_low")
    elif isentropic_eff_pct < b["warning_isentropic_efficiency_pct"]:
        status = _escalate(status, "WARNING")
        alerts.append(
            f"WARNING: Isentropic efficiency {isentropic_eff_pct}% below "
            f"{b['warning_isentropic_efficiency_pct']}% threshold"
        )
        symptoms.append("isentropic_efficiency_low")
    elif isentropic_eff_pct < b["degraded_isentropic_efficiency_pct"]:
        status = _escalate(status, "DEGRADED")
        alerts.append(
            f"DEGRADED: Isentropic efficiency {isentropic_eff_pct}% below "
            f"{b['degraded_isentropic_efficiency_pct']}% design band"
        )
        symptoms.append("isentropic_efficiency_low")

    if gross_heat_rate > b["critical_heat_rate_kj_kwh"]:
        status = _escalate(status, "CRITICAL")
        alerts.append(
            f"CRITICAL: Gross heat rate {gross_heat_rate} kJ/kWh exceeds "
            f"{b['critical_heat_rate_kj_kwh']} kJ/kWh"
        )
        symptoms.append("heat_rate_high")
    elif gross_heat_rate > b["warning_heat_rate_kj_kwh"]:
        status = _escalate(status, "WARNING")
        alerts.append(
            f"WARNING: Gross heat rate {gross_heat_rate} kJ/kWh exceeds "
            f"{b['warning_heat_rate_kj_kwh']} kJ/kWh"
        )
        symptoms.append("heat_rate_high")

    if backpressure_delta >= b["critical_condenser_delta_kpa"]:
        status = _escalate(status, "CRITICAL")
        alerts.append(
            f"CRITICAL: Condenser backpressure +{backpressure_delta} kPa above design"
        )
        symptoms.append("condenser_backpressure_high")
    elif backpressure_delta >= b["warning_condenser_delta_kpa"]:
        status = _escalate(status, "WARNING")
        alerts.append(
            f"WARNING: Condenser backpressure +{backpressure_delta} kPa above design"
        )
        symptoms.append("condenser_backpressure_high")

    if req.bearing_vibration_mm_s >= b["critical_bearing_vibration_mm_s"]:
        status = _escalate(status, "CRITICAL")
        alerts.append(
            f"CRITICAL: Bearing vibration {req.bearing_vibration_mm_s} mm/s RMS "
            f">= {b['critical_bearing_vibration_mm_s']} mm/s trip-prep threshold"
        )
        symptoms.append("bearing_vibration_high")
    elif req.bearing_vibration_mm_s >= b["warning_bearing_vibration_mm_s"]:
        status = _escalate(status, "WARNING")
        alerts.append(
            f"WARNING: Bearing vibration {req.bearing_vibration_mm_s} mm/s RMS "
            f">= {b['warning_bearing_vibration_mm_s']} mm/s alert threshold"
        )
        symptoms.append("bearing_vibration_high")

    if req.bearing_temp_c >= b["critical_bearing_temp_c"]:
        status = _escalate(status, "CRITICAL")
        alerts.append(
            f"CRITICAL: Bearing metal temperature {req.bearing_temp_c} C "
            f">= {b['critical_bearing_temp_c']} C limit"
        )
        symptoms.append("bearing_temp_high")
    elif req.bearing_temp_c >= b["warning_bearing_temp_c"]:
        status = _escalate(status, "WARNING")
        alerts.append(
            f"WARNING: Bearing metal temperature {req.bearing_temp_c} C "
            f">= {b['warning_bearing_temp_c']} C alert threshold"
        )
        symptoms.append("bearing_temp_high")

    return kpis, status, alerts, sorted(set(symptoms))

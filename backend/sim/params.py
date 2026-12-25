"""Every number the simulation uses, with its source and status.

status:
  datasheet  value printed in the manufacturer's specification sheet
  derived    computed from datasheet values (formula in the note)
  proxy      published value for a different but comparable product
  assumed    modelling assumption with no public source (must be justified or measured)
  scenario   experiment input chosen by the user, not a physical constant
"""
from __future__ import annotations

MIR600 = "MiR600 Specifications, Mobile Industrial Robots A/S, 2023-06-28"
MIR250 = "MiR250 Specifications, Mobile Industrial Robots A/S, 2023-06-28"
OTTO = "OTTO 1500 pallet lift module (other manufacturer), as reported in a web search result; verify before citing"

# name: (value, unit, status, source / note)
_TABLE = {
    "capacity_wh": (1630.0, "Wh", "datasheet", MIR600 + ": 1.63 kWh (34.2 Ah at 47.7 V)"),
    "v_max": (2.0, "m/s", "datasheet", MIR600 + ": maximum speed with maximum payload"),
    "acc_empty": (0.41, "m/s2", "datasheet", MIR600 + ": maximum acceleration, no payload"),
    "acc_loaded": (0.37, "m/s2", "datasheet", MIR600 + ": acceleration limit with maximum payload"),
    "payload_max_kg": (600.0, "kg", "datasheet", MIR600),
    "lift_max_kg": (500.0, "kg", "datasheet", MIR600 + ": maximum lifting capacity with MiR EU/US lift"),
    "runtime_loaded_h": (8.0 + 20.0 / 60.0, "h", "datasheet", MIR600 + ": active operation, maximum payload, 8 h 20 min"),
    "runtime_empty_h": (10.75, "h", "datasheet", MIR600 + ": active operation, no payload, 10 h 45 min"),
    "runtime_idle_h": (16.75, "h", "datasheet", MIR600 + ": standby (on and idle), 16 h 45 min"),
    "charge_10_90_min": (45.0, "min", "datasheet", MIR600 + ": 10 % to 90 % with MiR Charge 48V"),
    "cycles_to_80": (3000.0, "cycles", "datasheet", MIR600 + ": minimum full cycles before capacity drops below 80 %"),
    "robot_length": (1.35, "m", "datasheet", MIR600),
    "robot_width": (0.91, "m", "datasheet", MIR600),
    "robot_height": (0.322, "m", "datasheet", MIR600),
    "robot_mass_kg": (243.0, "kg", "datasheet", MIR600),
    "pos_tol_x_mm": (100.0, "mm", "datasheet", MIR600 + ": moving to position, X axis"),
    "pos_tol_y_mm": (83.0, "mm", "datasheet", MIR600 + ": moving to position, Y axis"),
    "dock_tol_mm": (3.0, "mm", "datasheet", MIR600 + ": docking to VL-marker, +-2 mm X, +-3 mm Y"),
    "dock_marker_s": (14.0, "s", "proxy", MIR250 + ": docking to a VL-marker, up to 14 s (MiR600 value not published)"),
    "undock_marker_s": (11.0, "s", "proxy", MIR250 + ": undocking from a VL-marker, up to 11 s"),
    "dock_charger_s": (44.0, "s", "proxy", MIR250 + ": docking to a charging station, up to 44 s"),
    "undock_charger_s": (8.0, "s", "proxy", MIR250 + ": undocking from a charging station, up to 8 s"),
    "lift_s": (4.0, "s", "proxy", OTTO + ": 60 mm lift in 4 s; MiR does not publish a lift time"),
    "decel_equals_accel": (1.0, "-", "assumed", "Braking deceleration taken equal to the acceleration limit"),
    "stop_at_corners": (1.0, "-", "assumed", "The robot stops at every 90 degree turn (conservative travel time)"),
    "power_linear_in_mass": (1.0, "-", "assumed", "Driving power interpolated linearly between no payload and 600 kg"),
    "charge_rate_outside_band": (1.0, "-", "assumed", "The 10-90 % charging rate is also used below 10 %; the taper above 90 % is not modelled (charge target is 80 %)"),
    "handling_power": (1.0, "-", "assumed", "Docking, lifting and undocking draw driving power for the current load"),
    "pallet_kg": (500.0, "kg", "scenario", "Pallet load; set to the lift limit by default"),
    "cart_kg": (250.0, "kg", "scenario", "Cart load; user input"),
    "due_min": (10.0, "min", "scenario", "An order is on time if delivered within this window"),
    "rescue_min": (30.0, "min", "scenario", "Recovery time for a robot that ran empty (thesis proposal, Table 7)"),
    "margin_pct": (2.0, "% of capacity", "scenario", "Safety margin m of the feasibility rule (experiment factor)"),
    "threshold_low": (20.0, "%", "scenario", "20/80 rule: charge below"),
    "charge_target": (80.0, "%", "scenario", "Charge up to (both rules)"),
    "init_soc_min": (25.0, "%", "scenario", "Initial battery range, lower end"),
    "init_soc_max": (90.0, "%", "scenario", "Initial battery range, upper end"),
}


class _P:
    def __getattr__(self, k):
        return _TABLE[k][0]


P = _P()

CAP = P.capacity_wh
P_LOADED = CAP / P.runtime_loaded_h   # W at 600 kg
P_EMPTY = CAP / P.runtime_empty_h     # W with no payload
P_IDLE = CAP / P.runtime_idle_h       # W on and idle
CHARGE_RATE = 80.0 / (P.charge_10_90_min / 60.0)  # % per hour
SOH_PER_WH = 0.20 / (P.cycles_to_80 * CAP)        # health lost per Wh charged

_DERIVED = {
    "p_loaded_w": (round(P_LOADED, 1), "W", "derived", "capacity / runtime at maximum payload"),
    "p_empty_w": (round(P_EMPTY, 1), "W", "derived", "capacity / runtime with no payload"),
    "p_idle_w": (round(P_IDLE, 1), "W", "derived", "capacity / standby time"),
    "charge_rate": (round(CHARGE_RATE, 2), "%/h", "derived", "80 % in 45 min (10 % to 90 %)"),
    "soh_per_cycle": (round(100 * 0.20 / P.cycles_to_80, 5), "%/full cycle", "derived", "20 % capacity loss over 3,000 full cycles, linear"),
}


def p_drive(mass_kg: float) -> float:
    """Driving power [W] for a payload, linear between the two datasheet points."""
    f = max(0.0, min(1.0, mass_kg / P.payload_max_kg))
    return P_EMPTY + (P_LOADED - P_EMPTY) * f


def acc(mass_kg: float) -> float:
    f = max(0.0, min(1.0, mass_kg / P.payload_max_kg))
    return P.acc_empty + (P.acc_loaded - P.acc_empty) * f


def leg_time(d: float, a: float, v: float) -> float:
    """Seconds for a straight leg of d metres, from standstill to standstill."""
    if d <= 0:
        return 0.0
    if d >= v * v / a:
        return 2.0 * v / a + (d - v * v / a) / v
    return 2.0 * (d / a) ** 0.5


def leg_dist(tau: float, d: float, a: float, v: float) -> float:
    """Distance covered after tau seconds of a straight leg of d metres."""
    T = leg_time(d, a, v)
    tau = max(0.0, min(T, tau))
    if d >= v * v / a:
        ta = v / a
        if tau < ta:
            return 0.5 * a * tau * tau
        if tau <= T - ta:
            return 0.5 * a * ta * ta + v * (tau - ta)
        return d - 0.5 * a * (T - tau) ** 2
    if tau < T / 2:
        return 0.5 * a * tau * tau
    return d - 0.5 * a * (T - tau) ** 2


def param_table() -> list[dict]:
    rows = []
    for name, (val, unit, status, src) in {**_TABLE, **_DERIVED}.items():
        rows.append({"name": name, "value": val, "unit": unit, "status": status, "source": src})
    return rows

"""Verification checks. Run from the backend folder: python -m pytest -q"""
from dataclasses import replace

import pytest

from sim import params as pm
from sim.engine import CHARGE, Config, Simulation, generate_orders, initial_socs
from sim.params import CAP, CHARGE_RATE, P, leg_dist, leg_time

CFG = Config(sim_hours=6.0)


def test_derived_values_match_datasheet():
    assert pm.P_LOADED == pytest.approx(1630 / (8 + 20 / 60))      # 195.6 W
    assert pm.P_EMPTY == pytest.approx(1630 / 10.75)               # 151.6 W
    assert pm.P_IDLE == pytest.approx(1630 / 16.75)                # 97.3 W
    assert 80.0 / CHARGE_RATE * 60 == pytest.approx(45.0)          # 10 -> 90 % in 45 min


def test_leg_time_trapezoid():
    # 20 m loaded: 5.41 s up, 4.59 s cruise, 5.41 s down
    assert leg_time(20, 0.37, 2.0) == pytest.approx(2 * 2 / 0.37 + (20 - 4 / 0.37) / 2)
    assert leg_time(1.0, 0.37, 2.0) == pytest.approx(2 * (1 / 0.37) ** 0.5)   # never reaches 2 m/s
    for d in (0.5, 5.0, 20.0):
        T = leg_time(d, 0.37, 2.0)
        assert leg_dist(0, d, 0.37, 2.0) == pytest.approx(0)
        assert leg_dist(T, d, 0.37, 2.0) == pytest.approx(d)
        assert leg_dist(T / 2, d, 0.37, 2.0) == pytest.approx(d / 2)


def test_common_random_numbers():
    a, b = generate_orders(CFG), generate_orders(CFG)
    assert [(o.t_arrive, o.kind, o.src.name, o.dst.name) for o in a] == \
           [(o.t_arrive, o.kind, o.src.name, o.dst.name) for o in b]
    assert initial_socs(CFG) == initial_socs(replace(CFG, n_robots=9))[:CFG.n_robots]


@pytest.mark.parametrize("rule", ["threshold", "feasibility"])
def test_energy_balance_and_range(rule):
    sim = Simulation(CFG, rule).run_until(CFG.sim_hours * 3600)
    start = initial_socs(CFG)
    for r in sim.robots:
        r.end_stat()
        assert -1e-6 <= r.soc <= 100 + 1e-6
        if r.n_depl == 0 and r.state != CHARGE and r.act is None:
            expected = start[r.id] - 100 * r.wh_used / CAP + 100 * r.wh_charged / CAP
            assert r.soc == pytest.approx(expected, abs=0.05)   # health change is < 0.01 %


def test_feasibility_rule_never_runs_empty_with_exact_prediction():
    sim = Simulation(Config(sim_hours=16.0), "feasibility").run_until(16 * 3600)
    assert sim.metrics()["depletions"] == 0


def test_no_orders_no_depletion():
    cfg = replace(CFG, pallets_per_h=0.0, carts_per_h=0.0)
    for rule in ("threshold", "feasibility"):
        assert Simulation(cfg, rule).run_until(6 * 3600).metrics()["depletions"] == 0


def test_running_empty_in_the_charger_queue_is_counted(monkeypatch):
    """One charger, many robots, huge idle drain: robots must be logged when they die waiting."""
    import sim.engine as eng
    monkeypatch.setattr(eng, "P_IDLE", 3000.0)
    cfg = replace(CFG, n_robots=8, n_chargers=1, pallets_per_h=120.0, carts_per_h=120.0, queue_aware=False)
    sim = Simulation(cfg, "threshold").run_until(6 * 3600)
    states = {d[2] for d in sim.depletions}
    assert eng.QUEUE in states


def test_battery_health_only_falls_when_charging():
    sim = Simulation(Config(sim_hours=16.0), "threshold").run_until(16 * 3600)
    for r in sim.robots:
        assert r.soh == pytest.approx(1.0 - 0.20 * r.wh_charged / (P.cycles_to_80 * CAP), rel=1e-9)
        assert (r.soh < 1.0) == (r.wh_charged > 0)


def test_snapshot_is_json_ready():
    import json
    sim = Simulation(CFG, "feasibility").run_until(1800)
    snap = sim.snapshot()
    json.dumps(snap)
    assert len(snap["robots"]) == CFG.n_robots

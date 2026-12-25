"""Pilot of the minimum-fleet search in Section 4.2.5 of the thesis proposal.

Settings from the proposal: 48 h per run after a 2 h warm-up, 20 paired seeds, a fleet
passes when at least 95 % of orders are on time and no robot runs empty.
Demand levels are scenario inputs, not yet calibrated to the proposal's 6, 8 and 10 robots.

Run from the project folder:  python tools/nmin_pilot.py
Writes results/nmin_pilot_48h.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from sim.engine import Config, Simulation  # noqa: E402

WARMUP_H = 2.0
DEMAND = {"low": (40, 30), "medium": (80, 60), "high": (120, 90)}   # pallets/h, carts/h
RULES = ("threshold", "feasibility")
MAX_ROBOTS = 12     # the charger queue in layout.py has 12 places


def run(rule: str, n: int, level: str, seed: int, hours: float) -> dict:
    pallets, carts = DEMAND[level]
    sim = Simulation(Config(n_robots=n, pallets_per_h=pallets, carts_per_h=carts,
                            seed=seed, sim_hours=WARMUP_H + hours), rule)
    sim.run_until(sim.horizon)
    judged = [o for o in sim.orders if o.t_arrive >= WARMUP_H * 3600 and o.due <= sim.horizon]
    on_time = sum(1 for o in judged if o.t_done is not None and o.t_done <= o.due)
    return {"n": n, "on_time_pct": round(100 * on_time / len(judged), 2), "ran_empty": len(sim.depletions),
            "pass": on_time / len(judged) >= 0.95 and not sim.depletions}


def search(job: tuple) -> dict:
    """Test fleets from a lower bound up to two robots past the first fleet that passes."""
    level, seed, rule, hours = job
    n, runs, first = max(2, sum(DEMAND[level]) // 32), [], None
    while n <= MAX_ROBOTS and (first is None or n <= first + 2):
        runs.append(run(rule, n, level, seed, hours))
        if first is None and runs[-1]["pass"]:
            first = n
        n += 1
    return {"level": level, "seed": seed, "rule": rule, "n_min": first, "runs": runs}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=48.0)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = ap.parse_args()
    jobs = [(lv, s, r, a.hours) for lv in DEMAND for s in range(1, a.seeds + 1) for r in RULES]
    with Pool(a.workers) as pool:
        res = pool.map(search, jobs, chunksize=1)
    summary = {}
    for lv in DEMAND:
        row = {"pallets_per_h": DEMAND[lv][0], "carts_per_h": DEMAND[lv][1]}
        per = {r: {x["seed"]: x["n_min"] for x in res if x["level"] == lv and x["rule"] == r} for r in RULES}
        for r in RULES:
            fleets = {}
            for x in res:
                if x["level"] == lv and x["rule"] == r:
                    for q in x["runs"]:
                        fleets.setdefault(q["n"], []).append(q["pass"])
            row[r] = {"n_min_all_seeds": min((n for n, p in fleets.items() if len(p) == a.seeds and all(p)), default=None),
                      "n_min_per_seed": [per[r][s] for s in sorted(per[r])]}
        d = [per["threshold"][s] - per["feasibility"][s] for s in sorted(per["threshold"])]
        row["robots_saved_per_seed"] = {"fewer": sum(x > 0 for x in d), "same": sum(x == 0 for x in d), "more": sum(x < 0 for x in d)}
        summary[lv] = row
    out = ROOT / "results" / f"nmin_pilot_{a.hours:g}h.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"settings": {"hours": a.hours, "warmup_h": WARMUP_H, "seeds": a.seeds, "chargers": Config.n_chargers},
                               "summary": summary, "runs": res}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()

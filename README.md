# AMR charging-rule simulator (3D, real time)

Compares the 20/80 threshold rule with the energy-feasibility rule for a MiR600 fleet,
side by side, on identical orders. The simulation runs in Python (SimPy); the browser
only draws what the server sends.

## Status (26 December 2026)

Work in progress for a master's thesis at SRH Berlin. All results below are preliminary.

![Orders finished by both rules in a simulated two-hour rush](docs/more-orders-in-a-rush.gif)

| Question | Preliminary result | Settings |
|---|---|---|
| Orders finished in a two-hour rush | 259.8 with the feasibility rule, 245.4 with 20/80 (about 6 % more) | 4 robots, 2 chargers, 120 pallets/h + 90 carts/h, 200 seeds |
| Orders finished in a full 8-hour shift | No real difference: 961.9 and 963.8 | Same settings, 200 seeds |
| **Smallest fleet (main thesis question)** | **No saving so far** (table below) | 48 h after a 2 h warm-up, 20 paired seeds, 2 chargers |

Smallest fleet with at least 95 % of orders on time and no robot running empty in all 20 seeds:

| Demand | 20/80 rule | Feasibility rule | Per seed: fewer / same / more robots |
|---|---|---|---|
| Low (40 pallets/h, 30 carts/h) | 4 | 4 | 0 / 17 / 3 |
| Medium (80, 60) | 6 | 7 | 1 / 18 / 1 |
| High (120, 90) | 9 | 9 | 0 / 16 / 4 |

In the two-hour rush the fleet is overloaded on purpose: about 420 orders arrive, more than four
robots can finish. The gain appears in that situation and is gone over a full shift.

These demand levels are scenario inputs and are not yet calibrated to the proposal's 6, 8 and 10
robots. Reproduce the second table with `python tools/nmin_pilot.py`; the output is in `results/`.

## Folder layout

```
backend/     Python simulation engine (SimPy) and FastAPI WebSocket server
  sim/       params.py (every value + source), layout.py, engine.py
  tests/     pytest suite
frontend/    React + Vite + Tailwind + three.js viewer (draws what the server sends)
tools/       minimum-fleet pilot and the scripts that make the GIF
results/     output of the pilot
docs/        GIF shown above
```

## Run

Two terminals:

```bash
cd backend
python -m pip install -r requirements.txt
python -m uvicorn server:app --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Tests: `cd backend && python -m pytest -q`.

## What is modelled

- Robot: MiR600 with pallet lift. Every value and its source is in `backend/sim/params.py`
  and in the "Parameters and sources" table at the bottom of the page.
- Hall: 30 m x 20 m, goods-in, three floor pallet rows, one or two production lines,
  dispatch, one to three chargers (`backend/sim/layout.py`).
- Tasks: pallet goods-in to storage, pallet storage to dispatch, cart storage to line.
- Time: straight legs with the datasheet acceleration limit and 2.0 m/s top speed; the robot
  stops at each corner. At speed 1x one simulated second is one real second.
- Energy: constant power per activity, derived from the datasheet runtimes.
- Charging: 10 to 90 % in 45 min (linear), charge target 80 %.
- Battery health: 20 % capacity loss over 3,000 full cycles, linear in energy charged.

## Parameter status

`datasheet`, `derived`, `proxy` (published value for another product), `assumed`
(no public source) and `scenario` (experiment input). Proxy and assumed values must be
replaced, measured or justified before results are used in the thesis.

## Not modelled yet

Congestion and collisions, storage inventory, the charging taper above 90 %, energy
variation between identical tasks, and the interruptible opportunity charging described in
Section 4.2.2 of the proposal. The error and margin runs for research question 3 have not
been done; the settings for them exist in `Config` (`bias`, `sigma`) and `params.py` (`margin_pct`).

Known corrections still to be made in `params.py`: robot mass 240 kg instead of 243 kg (listed only,
not used in any calculation); MiR600 sheet date 2 October 2024; lift time to be cited from the MiR
brochure of June 2024 (4.0 s up, 3.2 s down) instead of the OTTO value, with the shorter lowering time.

Known problem: the charger queue has 12 places, so a run stops with an error if more than
12 robots wait at once. The pilot therefore tests at most 12 robots.

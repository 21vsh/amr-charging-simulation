"""30 m x 20 m hall: goods-in, floor pallet storage, production lines, dispatch, chargers.

Coordinates in metres, x along the long side, y along the short side.
Robots drive on lanes: one main cross lane (y = MAIN_Y) and vertical aisle lanes.
No congestion or collision avoidance is modelled.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

W, D = 30.0, 20.0
MAIN_Y = 13.2
V_LANES = [8.6, 12.85, 17.35, 21.5]
ROW_X = [10.0, 14.5, 19.0]          # left edge of each floor-storage pallet row
ROW_LANE = [12.85, 17.35, 21.5]     # aisle lane each row is served from
LINE_Y = [2.2, 7.2]                 # conveyor y of production line 1 and 2
SLOTS_PER_ROW = 9


@dataclass(frozen=True)
class Loc:
    name: str
    kind: str
    pos: tuple
    lane: float | None = None   # x of the vertical lane it sits on, None = reached from the main lane


class Layout:
    def __init__(self, n_lines: int = 2, n_chargers: int = 2, n_robots: int = 4):
        self.n_lines, self.n_chargers = n_lines, n_chargers
        self.goods_in = [Loc(f"G{i + 1}", "goods_in", (7.4, 2.4 + 1.4 * i), 8.6) for i in range(3)]
        self.slots = []
        for r, x0 in enumerate(ROW_X):
            for k in range(SLOTS_PER_ROW):
                yc = 2.0 + 1.1 * k + 0.4
                self.slots.append(Loc(f"S{r + 1}-{k + 1}", "storage", (x0 + 1.2 + 0.85, yc), ROW_LANE[r]))
        self.lines = [Loc(f"L{i + 1}", "line", (21.85, LINE_Y[i] + 0.5), 21.5) for i in range(n_lines)]
        self.dispatch = [Loc(f"D{i + 1}", "dispatch", (23.8 + 1.7 * i, 14.5)) for i in range(3)]
        self.chargers = [Loc(f"C{i + 1}", "charger", (2.81 + 2.0 * i, 17.7)) for i in range(n_chargers)]
        self.queue = [Loc(f"Q{i + 1}", "queue", (9.6 + 1.8 * (i % 6), 18.3 + 0.0 * (i // 6))) for i in range(12)]
        self.parking = [Loc(f"P{i + 1}", "parking", (10.0 + 2.0 * (i % 6), 14.9 + 1.7 * (i // 6))) for i in range(max(12, n_robots))]

    # --- geometry -------------------------------------------------------------
    def path(self, a: Loc, b: Loc) -> list[tuple]:
        pts = [a.pos]
        if a.lane is not None and a.lane == b.lane:
            pts += [(a.lane, a.pos[1]), (b.lane, b.pos[1])]
        else:
            ax = a.lane if a.lane is not None else a.pos[0]
            bx = b.lane if b.lane is not None else b.pos[0]
            if a.lane is not None:
                pts.append((a.lane, a.pos[1]))
            pts += [(ax, MAIN_Y), (bx, MAIN_Y)]
            if b.lane is not None:
                pts.append((b.lane, b.pos[1]))
        pts.append(b.pos)
        clean = [pts[0]]
        for p in pts[1:]:
            if math.dist(p, clean[-1]) > 1e-6:
                clean.append(p)
        return clean

    def legs(self, a: Loc, b: Loc) -> list[float]:
        pts = self.path(a, b)
        return [math.dist(p, q) for p, q in zip(pts, pts[1:])]

    def dist(self, a: Loc, b: Loc) -> float:
        return sum(self.legs(a, b))

    # --- description for the 3D view -------------------------------------------
    def to_json(self) -> dict:
        slots = []
        for r, x0 in enumerate(ROW_X):
            for k in range(SLOTS_PER_ROW):
                slots.append({"x": x0, "y": 2.0 + 1.1 * k, "full": (r * 3 + k) % 4 != 3,
                              "h": [0.6, 0.9, 1.2][(r + k) % 3], "v": (r + k) % 2})
        return {
            "w": W, "d": D, "main_y": MAIN_Y, "v_lanes": V_LANES,
            "rows": [{"x": x - 0.3, "y": 1.7, "w": 1.8, "d": 10.2} for x in ROW_X],
            "slots": slots,
            "goods_in": {"x": 1.5, "y": 1.5, "w": 6.5, "d": 5.2,
                         "pallets": [[2, 2], [3.6, 2], [5.2, 2], [2, 3.4], [3.6, 3.4], [2, 4.8]]},
            "dispatch": {"x": 22.6, "y": 13.9, "w": 6.4, "d": 4.8,
                         "pallets": [[23, 15.6], [24.6, 15.6], [26.2, 15.6], [23, 17], [26.8, 17.2]]},
            "charge_zone": {"x": 1.5, "y": 15.6, "w": 2.0 + 2.0 * self.n_chargers, "d": 3.6},
            "lines": [{"y": LINE_Y[i], "pad": list(self.lines[i].pos)} for i in range(self.n_lines)],
            "chargers": [list(c.pos) for c in self.chargers],
        }

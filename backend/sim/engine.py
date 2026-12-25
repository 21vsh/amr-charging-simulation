"""SimPy model of a MiR600 fleet doing pallet and cart moves under a charging rule.

Common random numbers: the order stream and the initial battery levels depend
only on the configuration and the seed, never on the rule, so both rules see
exactly the same work.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np
import simpy

from .layout import Layout, Loc
from .params import (CAP, CHARGE_RATE, P, P_IDLE, SOH_PER_WH, acc, leg_dist, leg_time, p_drive)

IDLE = "idle"
TO_PICK = "to pickup"
PICK = "picking up"
TO_DROP = "carrying"
DROP = "dropping"
TO_CHARGER = "to charger"
QUEUE = "waiting for charger"
CHARGE = "charging"
TO_PARK = "to parking"
DEPLETED = "ran empty"
MAX_SCAN = 30
TICK_S = 5.0

KIND_LABEL = {"in": "Pallet: goods-in to storage", "out": "Pallet: storage to dispatch",
              "line": "Cart: storage to line"}


class Depleted(Exception):
    pass


@dataclass(frozen=True)
class Config:
    n_robots: int = 4
    n_lines: int = 2
    n_chargers: int = 2
    pallets_per_h: float = 40.0
    carts_per_h: float = 30.0
    seed: int = 1
    sim_hours: float = 16.0
    bias: float = 0.0      # prediction bias of the feasibility rule
    sigma: float = 0.0     # prediction noise
    queue_aware: bool = True


@dataclass
class Order:
    id: int
    kind: str          # in | out | line
    t_arrive: float
    src: Loc
    dst: Loc
    load: str          # pallet | cart
    mass: float
    due: float
    z_pred: float
    t_assign: float | None = None
    t_done: float | None = None
    robot: int | None = None
    est: float = 0.0
    attempts: int = 0


def generate_orders(cfg: Config) -> list[Order]:
    rng = np.random.default_rng([cfg.seed, 101])
    lay = Layout(cfg.n_lines, cfg.n_chargers, cfg.n_robots)
    total = cfg.pallets_per_h + cfg.carts_per_h
    out: list[Order] = []
    if total <= 0:
        return out
    horizon = cfg.sim_hours * 3600.0
    p_cart = cfg.carts_per_h / total
    t = 0.0
    while True:
        t += float(rng.exponential(3600.0 / total))
        if t >= horizon:
            break
        u, slot = float(rng.random()), lay.slots[int(rng.integers(len(lay.slots)))]
        pick = int(rng.integers(1_000_000))
        z = float(np.clip(rng.standard_normal(), -3, 3))
        if u < p_cart:
            o = Order(len(out), "line", t, slot, lay.lines[pick % len(lay.lines)], "cart", P.cart_kg, 0, z)
        elif u < p_cart + (1 - p_cart) / 2:
            o = Order(len(out), "in", t, lay.goods_in[pick % len(lay.goods_in)], slot, "pallet", P.pallet_kg, 0, z)
        else:
            o = Order(len(out), "out", t, slot, lay.dispatch[pick % len(lay.dispatch)], "pallet", P.pallet_kg, 0, z)
        o.due = t + P.due_min * 60.0
        out.append(o)
    return out


def initial_socs(cfg: Config) -> list[float]:
    rng = np.random.default_rng([cfg.seed, 202])
    vals = rng.uniform(P.init_soc_min, P.init_soc_max, size=64)
    return [float(v) for v in vals[:cfg.n_robots]]


class Robot:
    def __init__(self, sim: "Simulation", rid: int, loc: Loc, soc: float):
        self.sim, self.env, self.id = sim, sim.env, rid
        self.loc, self.pos, self.heading = loc, loc.pos, 0.0
        self.soc, self.soh = soc, 1.0
        self.state = IDLE
        self.reserved = False
        self.load: str | None = None
        self.order: Order | None = None
        self.cmds = simpy.Store(self.env)
        self.stat: float | None = None    # start of an idle / queue drain period
        self.act: tuple | None = None     # (t0, t1, soc0, soc1) of the running activity
        self.leg: tuple | None = None     # (t0, p0, p1, d, a, v) of the running straight leg
        self.chg: tuple | None = None     # (t0, soc0, target) while charging
        self.dead_sent = False
        self.n_charges = self.n_depl = 0
        self.wh_used = self.wh_charged = 0.0
        self.min_soc = soc
        self.proc = self.env.process(self.run())

    # --- live values ----------------------------------------------------------
    def pct(self, wh: float) -> float:
        return 100.0 * wh / (CAP * self.soh)

    def soc_now(self) -> float:
        now = self.env.now
        if self.chg is not None:
            t0, s0, target = self.chg
            return min(target, s0 + CHARGE_RATE * (now - t0) / 3600.0)
        if self.act is not None:
            t0, t1, s0, s1 = self.act
            f = 1.0 if t1 <= t0 else max(0.0, min(1.0, (now - t0) / (t1 - t0)))
            return s0 + (s1 - s0) * f
        if self.stat is not None and self.state in (IDLE, QUEUE):
            return max(0.0, self.soc - self.pct(P_IDLE * (now - self.stat) / 3600.0))
        return self.soc

    def pos_now(self) -> tuple:
        if self.leg is None:
            return self.pos
        t0, p0, p1, d, a, v = self.leg
        f = leg_dist(self.env.now - t0, d, a, v) / d
        return (p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)

    # --- bookkeeping ----------------------------------------------------------
    def begin_stat(self, state: str):
        self.state, self.stat = state, self.env.now

    def end_stat(self):
        if self.stat is None:
            return
        if self.state in (IDLE, QUEUE):
            wh = P_IDLE * (self.env.now - self.stat) / 3600.0
            wh = min(wh, self.soc / 100.0 * CAP * self.soh)
            self.wh_used += wh
            self.soc = max(0.0, self.soc - self.pct(wh))
            self.min_soc = min(self.min_soc, self.soc)
        self.stat = None

    def settle(self):
        """Bring an idle or queuing robot's battery up to date and catch one that ran empty."""
        if self.stat is None or self.state not in (IDLE, QUEUE):
            return
        st = self.state
        self.end_stat()
        self.begin_stat(st)
        if self.soc <= 0.0:
            if st == IDLE and not self.reserved:
                self.sim.assign(self, ("rescue",))
            elif st == QUEUE and not self.dead_sent:
                self.dead_sent = True
                self.proc.interrupt("dead")

    # --- activities -----------------------------------------------------------
    def spend(self, dur: float, power: float, state: str, leg: tuple | None = None):
        """A timed activity at constant power; raises Depleted if the battery hits 0 %."""
        self.state = state
        need = self.pct(power * dur / 3600.0)
        t0, s0 = self.env.now, self.soc
        if leg is not None:
            self.leg = (t0, *leg)
        if need > 0 and need >= s0:
            f = s0 / need
            self.act = (t0, t0 + dur * f, s0, 0.0)
            yield self.env.timeout(dur * f)
            self.wh_used += power * dur * f / 3600.0
            self.pos = self.pos_now()
            self.soc, self.act, self.leg, self.min_soc = 0.0, None, None, 0.0
            raise Depleted()
        self.act = (t0, t0 + dur, s0, s0 - need)
        yield self.env.timeout(dur)
        self.wh_used += power * dur / 3600.0
        self.soc, self.act = s0 - need, None
        self.min_soc = min(self.min_soc, self.soc)
        if leg is not None:
            self.pos, self.leg = leg[1], None

    def move(self, dest: Loc, mass: float, state: str):
        pts = self.sim.lay.path(self.loc, dest)
        a, v, pw = acc(mass), P.v_max, p_drive(mass)
        for p0, p1 in zip(pts, pts[1:]):
            d = math.dist(p0, p1)
            self.heading = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
            yield from self.spend(leg_time(d, a, v), pw, state, leg=(p0, p1, d, a, v))
        self.loc, self.pos = dest, dest.pos

    def do_task(self, o: Order):
        self.order, o.robot = o, self.id
        if o.t_assign is None:
            o.t_assign = self.env.now
        o.est = self.sim.task_time(self.loc, o)
        e, m = p_drive(0.0), p_drive(o.mass)
        yield from self.move(o.src, 0.0, TO_PICK)
        yield from self.spend(P.dock_marker_s, e, PICK)
        yield from self.spend(P.lift_s, m, PICK)
        self.load = o.load
        yield from self.spend(P.undock_marker_s, m, PICK)
        yield from self.move(o.dst, o.mass, TO_DROP)
        yield from self.spend(P.dock_marker_s, m, DROP)
        yield from self.spend(P.lift_s, m, DROP)
        self.load = None
        yield from self.spend(P.undock_marker_s, e, DROP)
        o.t_done = self.env.now
        self.sim.done.append(o)
        self.order = None

    def do_charge(self, target: float, towed: bool = False):
        sim = self.sim
        req = sim.chargers.request(priority=-1 if towed else int(self.soc * 100))
        qi = None

        def drop_req():
            if req.triggered:
                sim.chargers.release(req)
            else:
                req.cancel()

        if not req.triggered:
            if not towed:
                qi = sim.q_free.pop(0)
                try:
                    yield from self.move(sim.lay.queue[qi], 0.0, TO_CHARGER)
                except Depleted:
                    sim.q_free.append(qi)
                    drop_req()
                    raise
                self.begin_stat(QUEUE)
            try:
                yield req
            except simpy.Interrupt:
                self.end_stat()
                self.dead_sent = False
                if qi is not None:
                    sim.q_free.append(qi)
                drop_req()
                raise Depleted()
            if not towed:
                self.end_stat()
                sim.q_free.append(qi)
        sim.q_free.sort()
        slot = sim.slot_free.pop(0)
        cloc = sim.lay.chargers[slot]
        try:
            if towed:
                self.loc, self.pos = cloc, cloc.pos
            else:
                yield from self.move(cloc, 0.0, TO_CHARGER)
                self.heading = math.pi / 2
                yield from self.spend(P.dock_charger_s, p_drive(0.0), TO_CHARGER)
            s0 = self.soc
            if target > s0:
                self.state, self.chg = CHARGE, (self.env.now, s0, target)
                yield self.env.timeout((target - s0) / CHARGE_RATE * 3600.0)
                wh = (target - s0) / 100.0 * CAP * self.soh
                self.soc, self.chg = target, None
                self.wh_charged += wh
                self.soh -= SOH_PER_WH * wh
                self.n_charges += 1
            yield from self.spend(P.undock_charger_s, p_drive(0.0), TO_PARK)
        finally:
            sim.slot_free.append(slot)
            sim.slot_free.sort()
            sim.chargers.release(req)
        yield from self.move(sim.lay.parking[self.id], 0.0, TO_PARK)

    def do_rescue(self):
        sim = self.sim
        self.n_depl += 1
        sim.depletions.append((self.env.now, self.id, self.state))
        if self.order is not None:
            sim.requeue(self.order)
            self.order = None
        self.load, self.soc, self.act, self.leg, self.chg = None, 0.0, None, None, None
        self.state = DEPLETED
        yield self.env.timeout(P.rescue_min * 60.0)
        yield from self.do_charge(P.charge_target, towed=True)

    def run(self):
        while True:
            if not self.cmds.items:
                self.begin_stat(IDLE)
                self.sim.dispatch()
            cmd = yield self.cmds.get()
            self.reserved = False
            self.end_stat()
            try:
                if cmd[0] == "task":
                    yield from self.do_task(cmd[1])
                elif cmd[0] == "charge":
                    yield from self.do_charge(cmd[1])
                else:
                    yield from self.do_rescue()
            except Depleted:
                while True:
                    try:
                        yield from self.do_rescue()
                        break
                    except Depleted:
                        continue


class Simulation:
    """rule = 'threshold' (20/80) or 'feasibility'."""

    def __init__(self, cfg: Config, rule: str, orders: list[Order] | None = None):
        self.cfg, self.rule = cfg, rule
        self.env = simpy.Environment()
        self.lay = Layout(cfg.n_lines, cfg.n_chargers, cfg.n_robots)
        self.horizon = cfg.sim_hours * 3600.0
        self.orders = orders if orders is not None else generate_orders(cfg)
        self.pending: deque[Order] = deque()
        self.done: list[Order] = []
        self.depletions: list[tuple] = []
        self.chargers = simpy.PriorityResource(self.env, capacity=cfg.n_chargers)
        self.slot_free = list(range(cfg.n_chargers))
        self.q_free = list(range(len(self.lay.queue)))
        socs = initial_socs(cfg)
        self.robots = [Robot(self, i, self.lay.parking[i], socs[i]) for i in range(cfg.n_robots)]
        self.env.process(self._source())
        self.env.process(self._ticker())

    def run_until(self, t: float) -> "Simulation":
        t = min(t, self.horizon)
        if t > self.env.now:
            self.env.run(until=t)
        return self

    def _source(self):
        for o in self.orders:
            yield self.env.timeout(max(0.0, o.t_arrive - self.env.now))
            self.pending.append(o)
            self.dispatch()

    def _ticker(self):
        while True:
            yield self.env.timeout(TICK_S)
            self.dispatch()

    # --- energy and time of a task ---------------------------------------------
    def travel(self, a: Loc, b: Loc, mass: float) -> tuple[float, float]:
        """(seconds, Wh) to drive from a to b with a payload."""
        t = sum(leg_time(d, acc(mass), P.v_max) for d in self.lay.legs(a, b))
        return t, p_drive(mass) * t / 3600.0

    def task_time(self, loc: Loc, o: Order) -> float:
        handling = 2 * (P.dock_marker_s + P.lift_s + P.undock_marker_s)
        return self.travel(loc, o.src, 0.0)[0] + self.travel(o.src, o.dst, o.mass)[0] + handling

    def task_wh(self, loc: Loc, o: Order) -> float:
        e, m = p_drive(0.0), p_drive(o.mass)
        h = (P.dock_marker_s * e + P.lift_s * m + P.undock_marker_s * m
             + P.dock_marker_s * m + P.lift_s * m + P.undock_marker_s * e) / 3600.0
        return self.travel(loc, o.src, 0.0)[1] + self.travel(o.src, o.dst, o.mass)[1] + h

    def to_charger_wh(self, loc: Loc) -> float:
        return self.travel(loc, self.lay.chargers[0], 0.0)[1] + P.dock_charger_s * p_drive(0.0) / 3600.0

    def expected_queue_wait(self, soc_after: float, me: Robot) -> float:
        """Conservative wait [s] for a charger: one full charge per `capacity` robots ahead."""
        cap = self.chargers.capacity
        if len(self.robots) <= cap:
            return 0.0
        ahead = 0
        for r in self.robots:
            if r is me or r.state == CHARGE:
                continue
            if r.state in (QUEUE, TO_CHARGER, DEPLETED) or r.soc_now() < soc_after:
                ahead += 1
        full = (P.charge_target - 5.0) / CHARGE_RATE * 3600.0
        return (1 + ahead // cap) * full

    def need_pct(self, r: Robot, o: Order, soc: float) -> float:
        """Predicted battery share for approach + task + trip to the charger (+ queue drain)."""
        wh = self.task_wh(r.loc, o) + self.to_charger_wh(o.dst)
        need = r.pct(wh * max(0.0, 1.0 + self.cfg.bias + self.cfg.sigma * o.z_pred))
        if self.cfg.queue_aware:
            need += r.pct(P_IDLE * self.expected_queue_wait(soc - need, r) / 3600.0)
        return need

    def reserve_pct(self, r: Robot) -> float:
        wh = self.to_charger_wh(r.loc)
        if self.cfg.queue_aware:
            wh += P_IDLE * self.expected_queue_wait(r.soc, r) / 3600.0
        return r.pct(wh) + P.margin_pct

    def eligible(self, r: Robot, o: Order, soc: float) -> bool:
        if self.rule == "threshold":
            return soc >= P.threshold_low
        return soc >= self.need_pct(r, o, soc) + P.margin_pct

    # --- dispatcher (identical for both rules) ------------------------------------
    def assign(self, r: Robot, cmd: tuple):
        r.reserved = True
        r.cmds.put(cmd)

    def requeue(self, o: Order):
        o.robot = None
        o.attempts += 1
        self.pending.appendleft(o)

    def dispatch(self):
        for r in self.robots:
            r.settle()
        avail = [r for r in self.robots if r.state == IDLE and not r.reserved]
        if self.pending and avail:
            for o in list(self.pending)[:MAX_SCAN]:
                if not avail:
                    break
                best, best_key = None, None
                for r in avail:
                    if not self.eligible(r, o, r.soc):
                        continue
                    k = (round(self.lay.dist(r.loc, o.src), 1), r.soc, r.id)  # nearest, then lower battery
                    if best_key is None or k < best_key:
                        best, best_key = r, k
                if best is not None:
                    self.pending.remove(o)
                    avail.remove(best)
                    self.assign(best, ("task", o))
        hi = P.charge_target
        for r in self.robots:
            if r.state != IDLE or r.reserved:
                continue
            if self.rule == "threshold":
                if r.soc < P.threshold_low:
                    self.assign(r, ("charge", hi))
            elif r.soc < hi - 0.5 and (r.soc < self.reserve_pct(r) or self.pending):
                # below its own reserve, or still idle while orders wait (none of them fits)
                self.assign(r, ("charge", hi))

    # --- results -----------------------------------------------------------------
    def metrics(self) -> dict:
        now = self.env.now
        arrived = [o for o in self.orders if o.t_arrive <= now]
        done = [o for o in arrived if o.t_done is not None]
        on_time = sum(1 for o in done if o.t_done <= o.due)
        overdue = sum(1 for o in arrived if o.t_done is None and o.due < now)
        judged = len(done) + overdue
        by_kind = {}
        for k in KIND_LABEL:
            ds = [o for o in done if o.kind == k]
            by_kind[k] = {
                "label": KIND_LABEL[k], "count": len(ds),
                "wait_s": float(np.mean([o.t_assign - o.t_arrive for o in ds])) if ds else None,
                "task_s": float(np.mean([o.t_done - o.t_assign for o in ds])) if ds else None,
            }
        return {
            "arrived": len(arrived), "delivered": len(done), "on_time": on_time,
            "late": len(done) - on_time + overdue, "open": len(arrived) - len(done),
            "on_time_rate": (on_time / judged) if judged else None,
            "depletions": len(self.depletions),
            "charges": sum(r.n_charges for r in self.robots),
            "charging": sum(1 for r in self.robots if r.state == CHARGE),
            "queuing": sum(1 for r in self.robots if r.state == QUEUE),
            "min_soc": min(min(r.min_soc, r.soc_now()) for r in self.robots),
            "by_kind": by_kind,
        }

    def snapshot(self) -> dict:
        now = self.env.now
        robots = []
        for r in self.robots:
            x, y = r.pos_now()
            o = r.order
            robots.append({
                "id": r.id + 1, "x": round(x, 3), "y": round(y, 3), "heading": round(r.heading, 3),
                "state": r.state, "soc": round(r.soc_now(), 2), "soh": round(100 * r.soh, 4),
                "load": r.load,
                "task": (f"{KIND_LABEL[o.kind]} ({o.src.name} to {o.dst.name})" if o else None),
                "elapsed": round(now - o.t_assign, 1) if o and o.t_assign is not None else None,
                "est": round(o.est, 1) if o else None,
                "charges": r.n_charges,
            })
        log = [{"id": o.id + 1, "kind": o.kind, "robot": o.robot + 1,
                "wait_s": round(o.t_assign - o.t_arrive, 1), "task_s": round(o.t_done - o.t_assign, 1),
                "on_time": o.t_done <= o.due} for o in self.done[-8:]][::-1]
        return {"rule": self.rule, "robots": robots, "kpi": self.metrics(), "log": log}

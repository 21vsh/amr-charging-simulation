"""Real-time server: runs both charging rules on the same orders and streams their state.

Run with:  python -m uvicorn server:app --port 8000   (from the backend folder)
At speed 1 one simulated second takes one real second.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, replace

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from sim.engine import Config, Simulation, generate_orders
from sim.params import param_table

app = FastAPI(title="AMR charging-rule simulator")
SPEEDS = (1, 2, 5, 10, 60)
LIMITS = {"n_robots": (1, 12), "n_lines": (1, 2), "n_chargers": (1, 3),
          "pallets_per_h": (0, 400), "carts_per_h": (0, 400), "seed": (1, 9999)}


class Session:
    def __init__(self):
        self.cfg = Config()
        self.speed = 1
        self.playing = True
        self.start()

    def start(self):
        self.t = 0.0
        self.sims = [Simulation(self.cfg, rule, generate_orders(self.cfg)) for rule in ("threshold", "feasibility")]

    def hello(self) -> dict:
        return {"type": "hello", "config": asdict(self.cfg), "layout": self.sims[0].lay.to_json(),
                "speeds": SPEEDS, "limits": LIMITS}

    def handle(self, msg: dict) -> bool:
        """Apply a client message; returns True if the simulation was restarted."""
        kind = msg.get("type")
        if kind == "speed" and msg.get("value") in SPEEDS:
            self.speed = msg["value"]
        elif kind == "play":
            self.playing = bool(msg.get("value", True))
        elif kind == "config":
            changes = {}
            for k, (lo, hi) in LIMITS.items():
                if k in msg:
                    v = float(msg[k])
                    v = max(lo, min(hi, v))
                    changes[k] = int(v) if isinstance(getattr(self.cfg, k), int) else v
            self.cfg = replace(self.cfg, **changes)
            self.start()
            return True
        elif kind == "restart":
            self.start()
            return True
        return False

    def advance(self, wall_dt: float):
        if not self.playing:
            return
        horizon = self.cfg.sim_hours * 3600.0
        self.t = min(horizon, self.t + wall_dt * self.speed)
        for s in self.sims:
            s.run_until(self.t)

    def state(self) -> dict:
        return {"type": "state", "t": round(self.t, 2), "speed": self.speed, "playing": self.playing,
                "finished": self.t >= self.cfg.sim_hours * 3600.0,
                "sims": [s.snapshot() for s in self.sims]}


@app.get("/api/params")
def params():
    return param_table()


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    sess = Session()
    await ws.send_json(sess.hello())

    async def reader():
        while True:
            msg = await ws.receive_json()
            if sess.handle(msg):
                await ws.send_json(sess.hello())

    task = asyncio.create_task(reader())
    last = time.perf_counter()
    try:
        while not task.done():
            await asyncio.sleep(0.1)
            now = time.perf_counter()
            sess.advance(now - last)
            last = now
            await ws.send_json(sess.state())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        task.cancel()

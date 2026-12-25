"""Capture side-by-side frames of the real 3D view for the comparison GIF.

Runs both charging rules in the simulator (seed 1, default settings), feeds the states
to the built frontend frame by frame and saves one PNG per hall and frame.
Usage: python capture_frames.py <frontend build folder> <output folder> [--orders]
--orders captures the last 43 s of the two-hour rush for make_orders_gif.py instead, in the
dark colours of that clip and without the battery labels. The app itself is not changed: the
colours are swapped in the built script while it is served. Seed 77 is shown because its result
(246 vs 261 orders) is the closest to the average of seeds 1 to 200 (245 vs 260).
"""
import json
import mimetypes
import re
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from playwright.sync_api import sync_playwright
from sim.engine import Config, Simulation, generate_orders

ORDERS = "--orders" in sys.argv
if ORDERS:
    sys.argv.remove("--orders")
DIST, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
CFG = Config(seed=1, sim_hours=120.0)       # simulator defaults, longer horizon
T_SPLIT = 9685.0                            # first moment the two rules differ (seed 1)
T0, STEP, N = T_SPLIT - 8.0, 1.2, 100       # 120 s shown in 100 frames of 50 ms = 24x real time

if ORDERS:
    CFG = Config(seed=77, pallets_per_h=120.0, carts_per_h=90.0)
    STEP, N = 0.6, 73                       # 12x real time at 20 frames per second
    T0 = 7200.0 - (N - 1) * STEP            # ends exactly after two hours

THEME = {                                   # colour in the app: colour in the clip
    "#F8F7F3": "#01292D",                   # background
    "#EDEBE5": "#1D5A60", "#F6F5F1": "#2B5E63", "#E9E7E0": "#2B5E63", "#C9D6E2": "#4B8086",   # floor, walls, door
    "#DAD8D0": "#1F5358", "#4A4944": "#03191C", "#F5B301": "#3E7378",                         # floor grid, edges, lanes
    "#FAEEDA": "#2A6A70", "#EEEDFE": "#2A6A70", "#7F77DD": "#3E7378",                         # charging and line pads
    "#D6B27A": "#3C6569", "#DDAA6C": "#568488", "#E8C08E": "#659498",                         # pallets, boxes
    "#3B7FC4": "#2F6469", "#5DCAA5": "#4B8086", "#C9C7BE": "#5B8A8E", "#FFFFFF": "#9DBDBF",   # machines, carts
    "#888780": "#2F6469", "#378ADD": "#5B8A8E", "#55544F": "#10292C", "#B4B2A9": "#5B8A8E",   # small parts
    "#EF9F27": "#FFFFFF", "#E24B4A": "#FFF23A",   # robots: white = standard method, accent = my method
    "opacity:.8": "opacity:1",
}
NO_LABELS = """const c = CanvasRenderingContext2D.prototype;
c.fill = c.stroke = c.fillText = c.strokeText = c.fillRect = () => {};"""


def themed(js):
    js, n = re.subn(r"(y:\.225,c:)(\w+)(,basic:!0,edges:!1\}\),.{0,40}?y:\.286,)c:`#6F6E69`", r"\1\2\3c:\2,basic:!0", js)
    assert n == 1, "robot not found in the build"
    js, n = re.subn(r"(s:\[1\.1,\.9,\.7\],y:1,c:)\w+\[0\]", r"\1`#C9DCDD`", js)   # the load a robot carries
    assert n == 1, "load not found in the build"
    for a, b in THEME.items():
        assert a in js, f"{a} not found in the build"
        js = js.replace(a, b)
    return js


def shown(frame):
    """These two states only pick the colour: white for the left hall, the accent for the right one."""
    if not ORDERS:
        return frame
    sims = [{**s, "robots": [{**r, "state": st} for r in s["robots"]]} for s, st in zip(frame["sims"], ("charging", "ran empty"))]
    return {**frame, "sims": sims}


sims = [Simulation(CFG, r, generate_orders(CFG)) for r in ("threshold", "feasibility")]
hello = {"type": "hello", "config": asdict(CFG), "layout": sims[0].lay.to_json(),
         "speeds": [1, 2, 5, 10, 60],
         "limits": {k: [1, 400] for k in ("n_robots", "n_lines", "n_chargers", "pallets_per_h", "carts_per_h", "seed")}}
frames = []
for i in range(N):
    t = T0 + i * STEP
    for s in sims:
        s.run_until(t)
    frames.append({"type": "state", "t": t, "speed": 10, "playing": True, "finished": False,
                   "sims": [s.snapshot() for s in sims]})
(OUT / "frames.json").write_text(json.dumps(frames))

only = [int(a) for a in sys.argv[3:]] or range(N)
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    pg = b.new_page(viewport={"width": 1420, "height": 1000}, device_scale_factor=2)
    sock = {}
    if ORDERS:
        pg.add_init_script(NO_LABELS)

    def files(route):
        path = route.request.url.split("sim.test", 1)[1].split("?")[0]
        f = DIST / (path.lstrip("/") or "index.html")
        if ORDERS and f.suffix == ".js" and f.is_file():
            route.fulfill(body=themed(f.read_text(encoding="utf-8")), content_type="text/javascript")
        elif f.is_file():
            route.fulfill(body=f.read_bytes(), content_type=mimetypes.guess_type(f.name)[0] or "text/plain")
        else:
            route.fulfill(body="[]", content_type="application/json")

    def ws(w):
        sock["w"] = w
        w.send(json.dumps(hello))
        w.send(json.dumps(shown(frames[only[0]])))

    pg.route("**/*", files)
    pg.route_web_socket("**/ws", ws)
    pg.goto("http://sim.test/")
    pg.wait_for_function("document.querySelectorAll('canvas').length === 2")
    pg.wait_for_timeout(2500)
    cv = pg.locator("canvas")
    print("canvas", cv.nth(0).bounding_box(), cv.nth(1).bounding_box())
    for i in only:
        sock["w"].send(json.dumps(shown(frames[i])))
        pg.wait_for_timeout(380)            # let the robots glide to their exact position
        for k, name in enumerate("AB"):
            cv.nth(k).screenshot(path=str(OUT / f"{name}{i:03d}.png"))
    b.close()
print("saved", len(only), "frames")

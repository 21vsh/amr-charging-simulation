"""Build the comparison GIF from the captured 3D frames and the full 120 h run.

Usage: python make_gif.py <capture folder> <work folder> <output file without extension> [--public]
--public makes the version for companies: it does not say how the proposed method decides.
Every number on screen is computed here from the simulator (seed 1 for the run shown,
seeds 1 to 30 for the averages).
"""
import json
import math
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from sim.engine import Config, Simulation, generate_orders

RULES = ("threshold", "feasibility")
W, H, FPS = 1280, 720, 20
BG, INK, GREY, LINE = "#F8F7F3", "#1F1E1B", "#6B6963", "#DCDAD2"
PUBLIC = "--public" in sys.argv
AMBER, BLUE, GREEN = "#B8720F", "#1F6FB8", "#167A5B"
PX, PW, PH, PY = (16, 648), 616, 384, 132


def font(size, bold=False):
    return ImageFont.truetype("C:/Windows/Fonts/" + ("segoeuib.ttf" if bold else "segoeui.ttf"), size)


F = {k: font(*v) for k, v in {"title": (31, True), "h": (23, True), "p": (18, False), "b": (25, True),
                              "s": (17, False), "pill": (17, True), "big": (92, True), "mid": (27, True)}.items()}


def run_pair(seed):
    cfg = Config(seed=seed, sim_hours=120.0)
    return [Simulation(cfg, r, generate_orders(cfg)).run_until(cfg.sim_hours * 3600).metrics() for r in RULES]


def history(steps):
    """(charging stops, delivered) of both rules over the 120 h of seed 1."""
    cfg = Config(seed=1, sim_hours=120.0)
    sims = [Simulation(cfg, r, generate_orders(cfg)) for r in RULES]
    out = []
    for i in range(1, steps + 1):
        for s in sims:
            s.run_until(120 * 3600 * i / steps)
        out.append((120 * i / steps, [(sum(r.n_charges for r in s.robots), len(s.done)) for s in sims]))
    return out


def projector():
    """Same isometric camera as Scene.jsx, for a 650 x 405.5 canvas."""
    w, d, cw, ch = 30.0, 20.0, 650.0, 405.5
    pos, tgt = np.array([w / 2 + 40, 40, d / 2 + 40]), np.array([w / 2, 0.8, d / 2])
    f = (tgt - pos) / np.linalg.norm(tgt - pos)
    r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r)
    u = np.cross(r, f)
    zoom = min(cw / ((w + d) / math.sqrt(2) + 1.5), ch / ((w + d) / math.sqrt(6) + 3.6))
    def pr(x, y, z):
        v = np.array([x, z, y]) - tgt
        return ((cw / 2 + zoom * v @ r) * PW / cw, (ch / 2 - zoom * v @ u) * PH / ch)
    return pr


def head(d, right):
    d.text((16, 14), "Same robots, same orders, two charging rules", font=F["title"], fill=INK)
    d.text((W - 16, 24), right, font=F["p"], fill=GREY, anchor="ra")
    for k, (t, s, c) in enumerate((("Standard method: 20/80 rule" if PUBLIC else "Current method: 20/80 rule", "Charge below 20 %, up to 80 %", AMBER),
                                   ("My method: task first" if PUBLIC else "Proposed method: energy check",
                                    "Focus on the task, not on the battery percentage" if PUBLIC
                                    else "Take the task if the battery covers it and the trip to a charger", BLUE))):
        d.text((PX[k], 66), t, font=F["h"], fill=c)
        d.text((PX[k], 97), s, font=F["p"], fill=GREY)


def battery(d, x, y, w, h, soc, col, empty=False):
    d.rounded_rectangle((x, y, x + w, y + h), 4, outline=LINE if empty else col, width=2)
    d.rectangle((x + w + 1, y + h * .3, x + w + 4, y + h * .7), fill=LINE if empty else col)
    if soc > 0:
        d.rectangle((x + 4, y + 4, x + 4 + (w - 8) * soc / 100, y + h - 4), fill=col)


NEXT = "Takes the next order" if PUBLIC else "Enough battery: takes the next order"
TEXT = [{"to charger": ("Below 20 %: drives to the charger", AMBER), "charging": ("Charging, not working", AMBER)},
        {"idle": (NEXT, BLUE), "to pickup": (NEXT, BLUE),
         "picking up": ("Picks up the pallet", BLUE), "carrying": ("Carries the pallet to storage", BLUE),
         "dropping": ("Delivers the pallet", GREEN)}]


def scene_frames(cap, work):
    pr, states = projector(), json.loads((cap / "frames.json").read_text())
    split = False
    for i, st in enumerate(states):
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        head(d, "Simulation, 24× real time")
        split = split or st["sims"][0]["robots"][2]["state"] == "to charger"
        for k in (0, 1):
            im.paste(Image.open(cap / f"{'AB'[k]}{i:03d}.png").convert("RGB").resize((PW, PH), Image.LANCZOS), (PX[k], PY))
            d.rectangle((PX[k] - 1, PY - 1, PX[k] + PW, PY + PH), outline=BG, width=5)   # hide the app's own frame
            r = st["sims"][k]["robots"][2]
            txt, col = TEXT[k].get(r["state"], ("Finishes a delivery", GREY)) if split else ("Finishes a delivery", GREY)
            cx, cy = pr(r["x"], r["y"], 2.3 if r["load"] else 1.25)
            cx, cy = cx + PX[k], cy + PY
            d.rounded_rectangle((cx - 58, cy - 16, cx + 58, cy + 16), 16, fill=col)
            d.text((cx, cy - 1), f"R3  {r['soc']:.1f} %", font=F["pill"], fill="white", anchor="mm")
            y = PY + PH + 22
            d.rounded_rectangle((PX[k], y, PX[k] + PW, y + 112), 12, fill="white", outline=LINE, width=2)
            battery(d, PX[k] + 22, y + 24, 62, 28, r["soc"], col)
            d.text((PX[k] + 104, y + 20), f"Robot 3 at {r['soc']:.1f} %", font=F["b"], fill=INK)
            d.text((PX[k] + 104, y + 60), txt, font=F["mid"], fill=col)
        im.save(work / f"f{i:03d}.png")
    return len(states)


def count_frames(work, start, hist, mean):
    n0, n1 = (hist[-1][1][k][0] for k in (0, 1))
    for i, (h, v) in enumerate(hist + [hist[-1]]):
        last = i == len(hist)
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        head(d, f"Simulation, hour {h:.0f} of 120")
        for k, col in ((0, AMBER), (1, BLUE)):
            x, (chg, dele) = PX[k], v[k]
            d.rounded_rectangle((x, PY, x + PW, 530), 12, fill="white", outline=LINE, width=2)
            d.text((x + 24, PY + 8), str(chg), font=F["big"], fill=col)
            d.text((x + 150, PY + 52), "charging stops", font=F["mid"], fill=INK)
            for j in range(n0 if k == 1 and last else chg):
                battery(d, x + 26 + (j % 16) * 35.5, PY + 140 + (j // 16) * 34, 24, 18, 100 if j < chg else 0, col, j >= chg)
            d.text((x + 26, 478), f"{dele:,} orders delivered", font=F["mid"], fill=GREEN)
        if last:
            a, b = mean
            d.text((W / 2, 566), f"{100 * (1 - b['charges'] / a['charges']):.0f} % fewer charging stops for the same deliveries",
                   font=F["title"], fill=INK, anchor="mm")
            d.text((W / 2, 608), f"Average of 30 runs: {a['charges']:.1f} vs {b['charges']:.1f} stops.  On time {100 * a['on_time_rate']:.1f} % vs "
                   f"{100 * b['on_time_rate']:.1f} %.  Lowest battery {a['min_soc']:.0f} % vs {b['min_soc']:.0f} %.  No robot ran empty.",
                   font=F["p"], fill=INK, anchor="mm")
            d.text((W / 2, 642), "Simulation, not field data: 4 MiR600 robots, 2 chargers, 70 orders per hour, 120 hours. Run shown: seed 1.",
                   font=F["s"], fill=GREY, anchor="mm")
            d.text((W / 2, 684), "Master thesis, SRH Berlin (work in progress)", font=F["s"], fill=GREY, anchor="mm")
        for _ in range(int(2.4 * FPS) if last else 1):
            im.save(work / f"f{start:03d}.png"); start += 1
    return start


if __name__ == "__main__":
    cap, work, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("f*.png"):
        f.unlink()
    with ProcessPoolExecutor() as ex:
        runs = list(ex.map(run_pair, range(1, 31)))
    mean = [{k: float(np.mean([r[j][k] for r in runs])) for k in ("charges", "delivered", "on_time_rate", "min_soc", "depletions")} for j in (0, 1)]
    print("30-seed mean:", mean, "max depletions", max(r[j]["depletions"] for r in runs for j in (0, 1)))
    print("seeds with fewer stops:", sum(r[1]["charges"] < r[0]["charges"] for r in runs))
    n = count_frames(work, scene_frames(cap, work), history(40), mean)
    src = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(work / "f%03d.png")]
    subprocess.run(src + ["-filter_complex", "split[a][b];[a]palettegen=max_colors=200:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                          "-loop", "0", out + ".gif"], check=True)
    subprocess.run(src + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", out + ".mp4"], check=True)
    print(n, "frames,", n / FPS, "s")

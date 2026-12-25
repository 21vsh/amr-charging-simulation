"""Build the "more orders in a rush" GIF: same robots and orders, two charging rules, two hours.

Usage: python make_orders_gif.py <capture folder> <work folder> <output file without extension>
Capture first with: python capture_frames.py <frontend build> <capture folder> --orders

Scene 1 (6 s): the last 43 s of the rush at 12x speed, with a pause before and after.
Scene 2 (4 s): the result. Everything can be read from its first frame.
Every number on screen is computed here. The run shown is seed 77, the run whose result is
closest to the average of seeds 1 to 200. The text does not say how the proposed method decides.

Design: "Dark Precision" with the "petrol-lemon" palette and Archivo (OFL), chosen with
https://github.com/21vsh/singularity-ui-skill. Archivo is loaded from Google Fonts.
"""
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

if "--public" not in sys.argv:
    sys.argv.append("--public")
from make_gif import FPS, H, RULES, W, projector
from sim.engine import Config, Simulation, generate_orders

SEED, RUSH = 77, dict(pallets_per_h=120.0, carts_per_h=90.0)     # 210 orders/h, more than 4 robots can carry
HOLD, PLUS = 24, 16                                              # pause and "+1" in frames of 50 ms
SCENE_1, SCENE_2 = 6 * FPS, 4 * FPS
PW, PH, PY = 614, 383.5, 116                                     # size and top of a hall picture
PX = (25, 641)


def pair(seed):
    """Orders done after 2 h and after 8 h, and robots that ran empty, for both rules."""
    cfg, out = Config(seed=seed, **RUSH), []
    for r in RULES:
        s = Simulation(cfg, r, generate_orders(cfg)).run_until(7200)
        n2, dep = len(s.done), len(s.depletions)
        out.append((n2, len(s.run_until(8 * 3600).done), dep))
    return out


def scene_1(cap):
    """What changes from frame to frame: hall picture, orders done, busy robots, labels in the hall."""
    pr, states = projector(), json.loads((cap / "frames.json").read_text())
    assert len(states) == SCENE_1 - 2 * HOLD + 1

    def at(k, r, dz):
        x, y = pr(r["x"], r["y"], dz)
        return round(PX[k] + x * PW / 616), round(PY + y * PH / 384)

    out = []
    for i in [0] * HOLD + list(range(1, len(states))) + [len(states) - 1] * HOLD:
        halls = []
        for k in (0, 1):
            sim = states[i]["sims"][k]
            done, robots = sim["kpi"]["delivered"], sim["robots"]
            plus = []
            for j in range(max(1, i - PLUS + 1), i + 1):         # robots that finished an order just now
                a, b = states[j - 1]["sims"][k], states[j]["sims"][k]
                if b["kpi"]["delivered"] > a["kpi"]["delivered"]:
                    plus += [at(k, old, 1.6) for old, new in zip(a["robots"], b["robots"])
                             if old["state"] == "dropping" and new["state"] != "dropping"]
            halls.append({"img": f"{'AB'[k]}{i:03d}", "n": done, "busy": sum(1 for r in robots if r["task"]), "of": len(robots),
                          "charging": [at(k, r, 0) for r in robots if r["state"] == "charging"], "plus": plus})
        out.append(halls)
    return out


PAGE = """<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@400..700&display=block">
<style>
:root { --ground:#01292D; --ink:#EEF7F8; --ink-2:#A6B8B9; --ink-3:#899E9F; --line:rgba(238,247,248,.16); --accent:#F4EA68 }
* { margin:0; box-sizing:border-box }
body { width:1280px; height:720px; background:var(--ground); color:var(--ink); font:400 24px/1.3 Archivo; overflow:hidden; position:relative;
       font-variant-numeric:tabular-nums }
body > *, .s > *, #over > * { position:absolute; white-space:nowrap }
.s { inset:0 } .hide { display:none }
.name { font-size:34px; font-weight:600; letter-spacing:-.02em; line-height:1.1 }
.sub, .note { color:var(--ink-2) }
.num { font-size:136px; font-weight:600; letter-spacing:-.045em; line-height:100px; top:528px }
.what { left:0; top:530px } .what b { display:block; font-size:32px; font-weight:600; letter-spacing:-.015em; line-height:1.25; color:var(--ink) }
.what span { display:block; font-size:26px; line-height:1.35; color:var(--ink-2) }
.foot { left:48px; right:48px; top:664px; padding-top:14px; border-top:1px solid var(--line); display:flex; justify-content:space-between; font-size:20px; color:var(--ink-3) }
.rule { left:640px; top:36px; height:592px; width:1px; background:var(--line) }
img { width:614px; height:383.5px; clip-path:inset(3px round 12px) }
.tag { font-weight:600; font-size:24px } .lead { width:2px; background:var(--ink) }
.plus { font-size:30px; font-weight:700; transform:translate(-50%,-50%); text-shadow:0 0 6px var(--ground), 0 0 2px var(--ground) }
h1 { left:48px; top:40px; font-size:72px; font-weight:600; letter-spacing:-.03em; word-spacing:.06em; line-height:1 }
.note { left:48px; top:132px; font-size:27px }
.grid { display:grid; grid-template-columns:repeat(29,15px); gap:4.75px; top:270px }
.grid i { width:15px; height:15px; border-radius:3px; background:var(--ink-2) } .grid i.no { background:none; border:1px solid var(--ink-3) } .grid i.new { background:var(--accent) }
.me, .what .me { color:var(--accent) }
</style>
<body>
<div class="s" id="s1">
  <div class="name" style="left:48px;top:34px">Standard method</div><div class="sub" style="left:48px;top:76px">Charge below 20%, up to 80%</div>
  <div class="name me" style="left:664px;top:34px">My method</div><div class="sub" style="left:664px;top:76px">Task first, not battery percentage</div>
  <img id="h0" style="left:25px;top:116px"><img id="h1" style="left:641px;top:116px"><div id="over" style="inset:0"></div>
</div>
<div class="s hide" id="s2">
  <h1><span class="me">__PCT__% more orders</span> in a two-hour rush</h1>
  <div class="note">Average of 200 simulated runs. Over a full 8-hour shift, both methods deliver about the same.</div>
  <div class="name" style="left:48px;top:212px">Standard method</div><div class="name me" style="left:664px;top:212px">My method</div>
  <div class="grid" id="g0" style="left:48px"></div><div class="grid" id="g1" style="left:664px"></div>
</div>
<div class="num" id="n0" style="left:42px"></div><div class="what" id="w0" style="left:296px"></div>
<div class="num me" id="n1" style="left:658px"></div><div class="what" id="w1" style="left:912px"></div>
<div class="rule" id="rule"></div>
<div class="foot"><span id="setup"></span><span>Master’s thesis, SRH Berlin</span></div>
<script>
const S = __DATA__, $ = (i) => document.getElementById(i), last = S.at(-1), pics = {}
const [a, b] = last.map((h) => h.n)
for (const k of [0, 1]) for (let j = 0; j < b; j++) $('g' + k).append(document.createElement('i'))
window.ready = Promise.all([document.fonts.load('600 40px Archivo'), document.fonts.load('400 24px Archivo'),
  ...[...new Set(S.flat().map((h) => h.img))].map((n) => { const p = new Image(); p.src = '__CAP__/' + n + '.png'; pics[n] = p; return p.decode() })])
  .then(() => document.fonts.check('600 40px Archivo') && [...document.fonts].some((f) => f.family.includes('Archivo') && f.status === 'loaded'))
window.show = async (f) => {
  const two = f >= S.length, st = two ? last : S[f]
  $('s1').classList.toggle('hide', two); $('s2').classList.toggle('hide', !two)
  $('rule').style.top = two ? '212px' : '36px'; $('rule').style.height = two ? '416px' : '592px'
  $('setup').textContent = 'Simulation' + (two ? '' : ' at 12× speed') + ': four MiR600 robots, two chargers, same orders on both sides'
  let over = ''
  for (const k of [0, 1]) {
    const h = st[k]
    $('n' + k).textContent = h.n
    $('w' + k).innerHTML = '<b>orders done</b>' + (two ? (k ? `<span class="me">${b - a} more in this run</span>` : '<span>in this run</span>') : `<span>${h.busy} of ${h.of} robots on orders</span>`)
    if (two) [...$('g' + k).children].forEach((c, j) => { c.className = j < a ? '' : k && j - a < f - S.length - 7 ? 'new' : 'no' })
    else {
      $('h' + k).src = pics[h.img].src
      for (const [x, y] of h.charging) over += `<div class="lead" style="left:${x - 1}px;top:${y + 20}px;height:${398 - y}px"></div><div class="tag" style="left:${x - 26}px;top:422px">Charging</div>`
      for (const [x, y] of h.plus) over += `<div class="plus ${k ? 'me' : ''}" style="left:${x}px;top:${y - 12}px">+1</div>`
    }
  }
  $('over').innerHTML = over
  await Promise.all([$('h0'), $('h1')].map((i) => i.decode()))
}
</script>"""


def render(cap, work, data, pct, only=None):
    page = work / "page.html"
    page.write_text(PAGE.replace("__DATA__", json.dumps(data)).replace("__CAP__", cap.resolve().as_uri()).replace("__PCT__", str(pct)), encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto(page.resolve().as_uri())
        assert pg.evaluate("ready"), "Archivo did not load"
        for f in only or range(SCENE_1 + SCENE_2):
            pg.evaluate("f => show(f)", f)
            pg.screenshot(path=str(work / f"f{f:03d}.png"))
        b.close()


if __name__ == "__main__":
    cap, work, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    only = [int(a) for a in sys.argv[4:] if a.isdigit()]         # optional: only these frames, no encoding
    work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("f*.png"):
        f.unlink()
    with ProcessPoolExecutor() as ex:
        A = np.array(list(ex.map(pair, range(1, 201), chunksize=5)), float)
    mean, diff, run = A.mean(0), A[:, 1, 0] - A[:, 0, 0], A[SEED - 1, :, 0]
    print("means (2 h, 8 h, ran empty):", mean.round(2).tolist(), "more/equal/fewer", [int(x) for x in ((diff > 0).sum(), (diff == 0).sum(), (diff < 0).sum())])
    data, pct = scene_1(cap), round(100 * (mean[1, 0] / mean[0, 0] - 1))
    shown = [h["n"] for h in data[-1]]
    print("run shown:", shown, "busy robots:", [sorted({s[k]["busy"] for s in data}) for k in (0, 1)])
    assert shown == run.astype(int).tolist(), "the capture is from another run"
    assert round(100 * (shown[1] / shown[0] - 1)) == pct, "the run shown and the average must tell the same story"
    assert abs(mean[1, 1] / mean[0, 1] - 1) < 0.01, "a full shift is no longer about the same"
    render(cap, work, data, pct, only)
    if not only:
        src = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(work / "f%03d.png")]
        subprocess.run(src + ["-filter_complex", "split[a][b];[a]palettegen=max_colors=256:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                              "-loop", "0", out + ".gif"], check=True)
        subprocess.run(src + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", out + ".mp4"], check=True)
        print((SCENE_1 + SCENE_2) / FPS, "s")

import { useEffect, useState } from 'react'
import Scene from './Scene.jsx'
import { clock, mmss, stateColor, useSim } from './useSim.js'

const RULES = {
  threshold: { title: 'Rule A: 20/80 threshold', sub: 'Charge below 20 %, up to 80 %' },
  feasibility: { title: 'Rule B: energy feasibility', sub: 'Take the task if the battery covers task + trip to charger' },
}

function Stepper({ label, value, min, max, onChange }) {
  const btn = 'h-7 w-7 rounded-md border border-stone-300 bg-white text-stone-700 hover:bg-stone-50 disabled:opacity-40'
  return (
    <div className="flex items-center gap-2 text-sm text-stone-600">
      <span>{label}</span>
      <button className={btn} disabled={value <= min} onClick={() => onChange(value - 1)} aria-label={`Fewer ${label}`}>−</button>
      <span className="w-5 text-center font-medium text-stone-900">{value}</span>
      <button className={btn} disabled={value >= max} onClick={() => onChange(value + 1)} aria-label={`More ${label}`}>+</button>
    </div>
  )
}

function NumberField({ label, value, unit, onCommit }) {
  const [v, setV] = useState(String(value))
  useEffect(() => setV(String(value)), [value])
  const commit = () => {
    const n = Number(v)
    if (Number.isFinite(n) && n !== value) onCommit(n)
    else setV(String(value))
  }
  return (
    <label className="flex items-center gap-2 text-sm text-stone-600">
      <span>{label}</span>
      <input
        className="h-7 w-16 rounded-md border border-stone-300 bg-white px-2 text-right text-stone-900"
        value={v}
        inputMode="numeric"
        onChange={(e) => setV(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      />
      {unit && <span className="text-stone-400">{unit}</span>}
    </label>
  )
}

function Kpi({ label, value, tone }) {
  const color = tone === 'bad' ? 'text-red-600' : tone === 'warn' ? 'text-amber-600' : tone === 'good' ? 'text-emerald-600' : 'text-stone-900'
  return (
    <div className="rounded-lg bg-stone-100 px-3 py-1.5">
      <div className="text-[11px] text-stone-500">{label}</div>
      <div className={`text-base font-medium ${color}`}>{value}</div>
    </div>
  )
}

function RobotCard({ r }) {
  const col = stateColor(r.state)
  return (
    <div className="rounded-xl border border-stone-200 bg-white p-3">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium">R{r.id} · MiR600</span>
        <span className="text-xs" style={{ color: col }}>{r.state}</span>
      </div>
      <div className="mt-2 h-1.5 rounded-full bg-stone-100">
        <div className="h-1.5 rounded-full" style={{ width: `${Math.max(0, Math.min(100, r.soc))}%`, background: r.soc < 20 ? '#E24B4A' : '#1D9E75' }} />
      </div>
      <div className="mt-1 flex justify-between text-xs text-stone-500">
        <span>Battery {r.soc.toFixed(1)} %</span>
        <span>Health {r.soh.toFixed(3)} %</span>
      </div>
      <div className="mt-2 min-h-8 text-xs text-stone-700">{r.task || '—'}</div>
      <div className="font-mono text-xs text-stone-500">
        {r.task ? `${mmss(r.elapsed)} of ${mmss(r.est)} est.` : `${r.charges} charge${r.charges === 1 ? '' : 's'} so far`}
      </div>
    </div>
  )
}

function TaskTable({ kpi }) {
  return (
    <table className="w-full text-left text-xs">
      <thead className="text-stone-500">
        <tr>
          <th className="py-1 font-normal">Task type</th>
          <th className="py-1 text-right font-normal">Done</th>
          <th className="py-1 text-right font-normal">Wait to assign</th>
          <th className="py-1 text-right font-normal">Task time</th>
        </tr>
      </thead>
      <tbody>
        {Object.values(kpi.by_kind).map((k) => (
          <tr key={k.label} className="border-t border-stone-100">
            <td className="py-1">{k.label}</td>
            <td className="py-1 text-right font-mono">{k.count}</td>
            <td className="py-1 text-right font-mono">{mmss(k.wait_s)}</td>
            <td className="py-1 text-right font-mono">{mmss(k.task_s)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function RulePanel({ sim, layout }) {
  const meta = RULES[sim.rule]
  const k = sim.kpi
  const rate = k.on_time_rate == null ? '–' : `${(100 * k.on_time_rate).toFixed(1)} %`
  return (
    <section className="rounded-2xl border border-stone-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-medium">{meta.title}</h2>
          <p className="text-xs text-stone-500">{meta.sub}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Kpi label="On time" value={rate} />
          <Kpi label="Delivered" value={`${k.delivered} of ${k.arrived}`} />
          <Kpi label="Charging" value={k.queuing ? `${k.charging} + ${k.queuing} waiting` : k.charging} tone={k.queuing ? 'warn' : undefined} />
          <Kpi label="Ran empty" value={k.depletions} tone={k.depletions ? 'bad' : 'good'} />
        </div>
      </div>
      <div className="mt-3 aspect-[16/10] w-full overflow-hidden rounded-xl border border-stone-200">
        <Scene layout={layout} robots={sim.robots} />
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-3 2xl:grid-cols-4">
        {sim.robots.map((r) => <RobotCard key={r.id} r={r} />)}
      </div>
      <div className="mt-3 rounded-xl border border-stone-200 p-3">
        <TaskTable kpi={k} />
        <p className="mt-2 text-[11px] text-stone-500">
          Lowest battery so far {k.min_soc.toFixed(1)} % · {k.charges} charging stops · {k.open} orders open
        </p>
      </div>
    </section>
  )
}

const STATUS_STYLE = {
  datasheet: 'bg-emerald-50 text-emerald-700',
  derived: 'bg-sky-50 text-sky-700',
  proxy: 'bg-amber-50 text-amber-700',
  assumed: 'bg-red-50 text-red-700',
  scenario: 'bg-stone-100 text-stone-600',
}

function Params() {
  const [rows, setRows] = useState(null)
  useEffect(() => {
    fetch('/api/params').then((r) => r.json()).then(setRows).catch(() => setRows([]))
  }, [])
  if (!rows) return null
  return (
    <details className="rounded-2xl border border-stone-200 bg-white p-4">
      <summary className="cursor-pointer text-sm font-medium">Parameters and sources ({rows.length})</summary>
      <table className="mt-3 w-full text-left text-xs">
        <thead className="text-stone-500">
          <tr><th className="py-1 font-normal">Parameter</th><th className="py-1 text-right font-normal">Value</th><th className="py-1 pl-3 font-normal">Status</th><th className="py-1 font-normal">Source</th></tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.name} className="border-t border-stone-100 align-top">
              <td className="py-1 font-mono">{p.name}</td>
              <td className="py-1 text-right font-mono">{Number(p.value.toFixed(3))} {p.unit}</td>
              <td className="py-1 pl-3"><span className={`rounded px-1.5 py-0.5 ${STATUS_STYLE[p.status]}`}>{p.status}</span></td>
              <td className="py-1 text-stone-600">{p.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

export default function App() {
  const { hello, state, status, send } = useSim()
  if (!hello || !state) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-stone-500">
        {status === 'offline'
          ? 'The simulation server is not running. Start it from the backend folder: python -m uvicorn server:app --port 8000'
          : 'Connecting to the simulation…'}
      </div>
    )
  }
  const cfg = hello.config
  const lim = hello.limits
  const set = (patch) => send({ type: 'config', ...patch })
  const seg = 'px-3 py-1 text-sm'
  return (
    <div className="mx-auto max-w-[1800px] space-y-4 p-4">
      <header className="rounded-2xl border border-stone-200 bg-white p-4">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <h1 className="text-lg font-medium">AMR charging-rule simulator</h1>
          <button
            className="h-8 rounded-md border border-stone-300 bg-white px-3 text-sm hover:bg-stone-50"
            onClick={() => send({ type: 'play', value: !state.playing })}
          >
            {state.playing ? 'Pause' : 'Play'}
          </button>
          <div className="flex items-baseline gap-2">
            <span className="text-xs text-stone-500">Shift clock</span>
            <span className="font-mono text-lg font-medium">{clock(state.t)}</span>
            <span className="text-xs text-stone-400">of {cfg.sim_hours} h</span>
          </div>
          <div className="flex overflow-hidden rounded-md border border-stone-300">
            {hello.speeds.map((s) => (
              <button
                key={s}
                className={`${seg} ${state.speed === s ? 'bg-sky-50 text-sky-700' : 'bg-white text-stone-600 hover:bg-stone-50'}`}
                onClick={() => send({ type: 'speed', value: s })}
              >
                {s}×
              </button>
            ))}
          </div>
          <span className={`text-xs ${status === 'live' ? 'text-emerald-600' : 'text-red-600'}`}>
            {state.finished ? 'Shift finished' : status === 'live' ? (state.speed === 1 ? 'Real time' : `${state.speed}× real time`) : 'Reconnecting…'}
          </span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2">
          <Stepper label="Robots" value={cfg.n_robots} min={lim.n_robots[0]} max={lim.n_robots[1]} onChange={(v) => set({ n_robots: v })} />
          <Stepper label="Lines" value={cfg.n_lines} min={lim.n_lines[0]} max={lim.n_lines[1]} onChange={(v) => set({ n_lines: v })} />
          <Stepper label="Chargers" value={cfg.n_chargers} min={lim.n_chargers[0]} max={lim.n_chargers[1]} onChange={(v) => set({ n_chargers: v })} />
          <NumberField label="Pallets" unit="per hour" value={cfg.pallets_per_h} onCommit={(v) => set({ pallets_per_h: v })} />
          <NumberField label="Carts" unit="per hour" value={cfg.carts_per_h} onCommit={(v) => set({ carts_per_h: v })} />
          <NumberField label="Seed" value={cfg.seed} onCommit={(v) => set({ seed: v })} />
          <button className="h-7 rounded-md border border-stone-300 bg-white px-3 text-sm hover:bg-stone-50" onClick={() => send({ type: 'restart' })}>
            Restart shift
          </button>
          <span className="text-xs text-stone-400">Changing a value restarts the shift. Both rules get the same orders.</span>
        </div>
      </header>

      <div className="grid gap-4 xl:grid-cols-2">
        {state.sims.map((s) => <RulePanel key={s.rule} sim={s} layout={hello.layout} />)}
      </div>

      <Params />
    </div>
  )
}

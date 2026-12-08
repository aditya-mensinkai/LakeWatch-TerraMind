import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { Callout } from '../components/Callout'
import { scaleLinear } from 'd3-scale'
import { line as d3line } from 'd3-shape'

const W = 640, H = 160, M = { t: 10, r: 12, b: 20, l: 30 }

/**
 * 4g: TerraMind drift against the simple index layer, over time.
 *
 * The brief is explicit: state this honestly, and DO NOT claim one is better.
 * So the chart shows both series on their own axes and reports their rank
 * correlation as a descriptive statistic -- with a note that agreement between
 * two signals is not evidence that either is right, and that accuracy is unknown
 * for both.
 */
export function CompareChart() {
  const app = useApp()
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null

  const g = useMemo(() => {
    if (!ts) return null
    const s = ts.series.filter((r) => r.drift_mean !== null && r.open_water_frac !== null)
    if (s.length < 3) return null
    const t0 = Date.parse(s[0]!.date), t1 = Date.parse(s[s.length - 1]!.date)
    const x = scaleLinear().domain([t0, t1]).range([M.l, W - M.r])
    const yD = scaleLinear().domain([0, Math.max(0.7, ...s.map((r) => r.drift_mean!))]).range([H - M.b, M.t])
    const yO = scaleLinear().domain([0, 1]).range([H - M.b, M.t])
    const driftPath = d3line<[number, number]>().x((d) => x(d[0])).y((d) => yD(d[1]))(
      s.map((r) => [Date.parse(r.date), r.drift_mean!] as [number, number])) ?? ''
    const waterPath = d3line<[number, number]>().x((d) => x(d[0])).y((d) => yO(d[1]))(
      s.map((r) => [Date.parse(r.date), r.open_water_frac!] as [number, number])) ?? ''

    // Spearman rank correlation, descriptive only
    const rank = (a: number[]) => {
      const idx = a.map((v, i) => [v, i] as const).sort((p, q) => p[0] - q[0])
      const r = new Array(a.length).fill(0)
      idx.forEach(([, i], k) => { r[i] = k })
      return r
    }
    const d = rank(s.map((r) => r.drift_mean!))
    const o = rank(s.map((r) => r.open_water_frac!))
    const n = d.length
    const md = d.reduce((a, b) => a + b, 0) / n
    const mo = o.reduce((a, b) => a + b, 0) / n
    let num = 0, sd = 0, so = 0
    for (let i = 0; i < n; i++) {
      num += (d[i]! - md) * (o[i]! - mo)
      sd += (d[i]! - md) ** 2
      so += (o[i]! - mo) ** 2
    }
    const rho = sd && so ? num / Math.sqrt(sd * so) : NaN
    return { driftPath, waterPath, rho, n, x }
  }, [ts])

  if (!g) return <div className="panel p-4"><span className="label-instrument">comparison unavailable</span></div>

  return (
    <div className="panel p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="label-instrument">embedding drift vs the simple index layer</span>
        <div className="flex items-center gap-2">
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-drift-400" /><span className="text-2xs text-ink-200">drift</span></span>
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-water-300" /><span className="text-2xs text-ink-200">open water</span></span>
          <ProvenanceChip metric="drift" label="drift" />
          <ProvenanceChip metric="open_water_frac" label="index" />
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 block w-full" role="img"
        aria-label="Embedding drift and the open-water index over time, on separate axes">
        {[0, 0.5, 1].map((v) => (
          <line key={v} x1={M.l} x2={W - M.r} y1={M.t + (1 - v) * (H - M.t - M.b)} y2={M.t + (1 - v) * (H - M.t - M.b)}
            stroke="rgba(255,255,255,0.05)" />
        ))}
        <path d={g.driftPath} fill="none" stroke="var(--color-drift-400)" strokeWidth={1.5} strokeOpacity={0.9} />
        <path d={g.waterPath} fill="none" stroke="var(--color-water-300)" strokeWidth={1.5} />
      </svg>

      <div className="mt-2 flex flex-wrap items-center gap-3">
        <div className="value-data text-2xs text-ink-200">
          Spearman rho = {Number.isFinite(g.rho) ? g.rho.toFixed(2) : '—'} over {g.n} observations
        </div>
        <span className="chip">descriptive only</span>
        <span className="chip badge-unknown">accuracy unknown for both</span>
      </div>

      <Callout tone="limit" className="mt-2" eyebrow="Not a horse race" title="No claim that either signal is better">
        The two series agree to a degree ({Number.isFinite(g.rho) ? g.rho.toFixed(2) : '—'} rank
        correlation), but agreement is not accuracy. Without human labels there is no way to say
        which one, if either, tracks the lake correctly &mdash; only that they are measuring
        related things. And the drift threshold itself sits in an empty band, so a drift crossing
        is weaker evidence than the correlation makes it look.
      </Callout>
    </div>
  )
}
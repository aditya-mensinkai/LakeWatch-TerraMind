import { useMemo, useRef } from 'react'
import { scaleLinear } from 'd3-scale'
import { line as d3line } from 'd3-shape'
import { useApp } from '../state/AppState'
import { useThresholds } from '../lib/thresholds'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { dateShort, pct } from '../lib/format'

const W = 1000
const H = 220
const M = { t: 14, r: 54, b: 26, l: 34 }

/**
 * The linked time-series chart.
 *
 * Two measures on one time axis: the core open-water fraction (left axis) and
 * the embedding drift (right axis). They are deliberately NOT rescaled to
 * coincide -- each gets its own axis, and that is stated, because overlaying
 * two series on a shared axis is the easiest way to imply a correlation that
 * has not been measured.
 *
 * The brush is pointer-driven: dragging sets the map/explorer date. The gap
 * between the fitting and held-out windows is left as empty space.
 */
export function TimeSeriesChart() {
  const app = useApp()
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
  const svgRef = useRef<SVGSVGElement>(null)
  const th = useThresholds()
  const dragging = useRef(false)

  const geom = useMemo(() => {
    if (!ts) return null
    const s = ts.series
    const t0 = Date.parse('2017-01-01T00:00:00Z')
    const t1 = Date.parse('2026-12-31T00:00:00Z')
    const x = scaleLinear().domain([t0, t1]).range([M.l, W - M.r])
    const yW = scaleLinear().domain([0, 1]).range([H - M.b, M.t])
    const drifts = s.map((r) => r.drift_mean).filter((v): v is number => v !== null)
    const dmax = Math.max(0.7, ...drifts)
    const yD = scaleLinear().domain([0, dmax]).range([H - M.b, M.t])

    const waterPts = s.filter((r) => r.open_water_frac !== null)
      .map((r) => [Date.parse(r.date), r.open_water_frac!] as [number, number])
    const driftPts = s.filter((r) => r.drift_mean !== null)
      .map((r) => [Date.parse(r.date), r.drift_mean!] as [number, number])

    const waterPath = d3line<[number, number]>().x((d) => x(d[0])).y((d) => yW(d[1]))(waterPts) ?? ''
    const driftPath = d3line<[number, number]>().x((d) => x(d[0])).y((d) => yD(d[1]))(driftPts) ?? ''

    const yearTicks = Array.from({ length: 10 }, (_, i) => 2017 + i).map((y) => Date.parse(`${y}-01-01T00:00:00Z`))
    return { x, yW, yD, waterPath, driftPath, dmax, yearTicks, s }
  }, [ts])

  if (!ts || !geom) return <div className="panel p-4"><span className="label-instrument">chart unavailable</span></div>

  const { x, yW, yD, waterPath, driftPath, dmax, yearTicks } = geom
  const d0 = Date.parse(ts.windows.baseline_fitting?.[0] ?? '2017-10-01')
  const d1 = Date.parse(ts.windows.baseline_fitting?.[1] ?? '2024-02-29')
  const g0 = Date.parse(ts.windows.gap_scored_by_neither?.[0] ?? '2024-03-01')
  const g1 = Date.parse(ts.windows.gap_scored_by_neither?.[1] ?? '2024-09-30')
  const h0 = Date.parse(ts.windows.heldout?.[0] ?? '2024-10-01')
  const h1 = Date.parse(ts.windows.heldout?.[1] ?? '2026-11-30')

  const cur = app.date ? Date.parse(app.date) : null

  const setFromEvent = (clientX: number) => {
    const el = svgRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const px = ((clientX - rect.left) / rect.width) * W
    const t = x.invert(px)
    // snap to the nearest observation date in the app's list
    let best = 0, bestD = Infinity
    app.dates.forEach((d, i) => {
      const dist = Math.abs(Date.parse(d) - t)
      if (dist < bestD) { bestD = dist; best = i }
    })
    app.setDateIndex(best)
  }

  return (
    <div className="panel p-3" data-chart="timeseries">
      <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
        <span className="label-instrument">open water and drift over time</span>
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-water-300" /><span className="text-2xs text-ink-200">open water &times;0-100%</span></span>
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-drift-400" /><span className="text-2xs text-ink-200">drift &times;0-{dmax.toFixed(2)}</span></span>
          <ProvenanceChip metric="open_water_frac" label="water" />
          <ProvenanceChip metric="drift" label="drift" />
        </div>
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className="block w-full cursor-crosshair touch-none"
        role="img"
        aria-label="Core open-water fraction and embedding drift over time; drag to select a date"
        onPointerDown={(e) => { dragging.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); setFromEvent(e.clientX) }}
        onPointerMove={(e) => { if (dragging.current) setFromEvent(e.clientX) }}
        onPointerUp={() => { dragging.current = false }}
        onPointerCancel={() => { dragging.current = false }}
      >
        {/* windows */}
        <rect x={x(d0)} y={M.t} width={Math.max(0, x(d1) - x(d0))} height={H - M.t - M.b} fill="rgba(53,214,234,0.05)" />
        <rect x={x(g0)} y={M.t} width={Math.max(0, x(g1) - x(g0))} height={H - M.t - M.b} fill="rgba(255,255,255,0.03)" />
        <rect x={x(h0)} y={M.t} width={Math.max(0, x(h1) - x(h0))} height={H - M.t - M.b} fill="rgba(255,61,139,0.06)" />
        <text x={x(d0) + 4} y={M.t + 10} fontSize="9" fill="#5d7484" fontFamily="var(--font-mono)">BASELINE-FITTING</text>
        <text x={x(g0) + 4} y={M.t + 10} fontSize="9" fill="#5d7484" fontFamily="var(--font-mono)">GAP</text>
        <text x={x(h0) + 4} y={M.t + 10} fontSize="9" fill="#ff7fb2" fontFamily="var(--font-mono)">HELD-OUT</text>

        {/* axes */}
        {yearTicks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={M.t} y2={H - M.b} stroke="rgba(255,255,255,0.06)" />
            <text x={x(t)} y={H - 8} fontSize="9" fill="#5d7484" textAnchor="middle" fontFamily="var(--font-mono)">
              {new Date(t).getUTCFullYear()}
            </text>
          </g>
        ))}
        {[0, 0.5, 1].map((v) => (
          <text key={v} x={M.l - 4} y={yW(v) + 3} fontSize="9" fill="#5d7484" textAnchor="end" fontFamily="var(--font-mono)">
            {v * 100}%
          </text>
        ))}
        {[0, dmax / 2, dmax].map((v) => (
          <text key={v} x={W - M.r + 4} y={yD(v) + 3} fontSize="9" fill="#8d5b74" fontFamily="var(--font-mono)">
            {v.toFixed(2)}
          </text>
        ))}
        {/* drift thresholds -- both read from timeseries.json */}
        {th.driftChange !== null ? (
          <g>
            <line x1={M.l} x2={W - M.r} y1={yD(th.driftChange)} y2={yD(th.driftChange)}
              stroke="rgba(255,61,139,0.45)" strokeDasharray="4 3" />
            <text x={W - M.r - 2} y={yD(th.driftChange) - 3} fontSize="8" fill="#ff7fb2" textAnchor="end" fontFamily="var(--font-mono)">
              change {th.driftChange.toFixed(2)}
            </text>
          </g>
        ) : null}
        {th.driftElevated !== null ? (
          <line x1={M.l} x2={W - M.r} y1={yD(th.driftElevated)} y2={yD(th.driftElevated)}
            stroke="rgba(255,61,139,0.22)" strokeDasharray="2 4" />
        ) : null}

        <path d={driftPath} fill="none" stroke="var(--color-drift-400)" strokeWidth={1.2} strokeOpacity={0.85} />
        <path d={waterPath} fill="none" stroke="var(--color-water-300)" strokeWidth={1.8} />

        {/* the current date */}
        {cur ? (
          <g>
            <line x1={x(cur)} x2={x(cur)} y1={M.t} y2={H - M.b} stroke="#fff" strokeWidth={1.4} />
            <circle cx={x(cur)} cy={yW(ts.series.find((r) => r.date === app.date)?.open_water_frac ?? 0)} r={3.2}
              fill="var(--color-ink-950)" stroke="#fff" strokeWidth={1.4} />
          </g>
        ) : null}

        {/* alert markers */}
        {ts.alerts.map((a, i) => {
          const t = Date.parse(a.date)
          if (!Number.isFinite(t)) return null
          return (
            <circle key={i} cx={x(t)} cy={H - M.b} r={2.6}
              fill={a.raised === false ? 'none' : 'var(--color-caution-400)'}
              stroke={a.raised === false ? 'var(--color-drift-400)' : 'none'}
              strokeDasharray={a.raised === false ? '1 1' : undefined}>
              <title>{`${a.rule_id} ${a.date}${a.raised === false ? ' (not raised)' : ''}`}</title>
            </circle>
          )
        })}
      </svg>

      <div className="mt-1 flex flex-wrap items-center gap-3 text-2xs text-ink-400">
        <span>{app.date ? dateShort(app.date) : ''} &middot; open water {pct(ts.series.find((r) => r.date === app.date)?.open_water_frac ?? null, 1)}</span>
        <span>&bull; drag to scrub &bull; filled dot = alert raised, hollow = a gap that should have raised one (the Phase 10 defect)</span>
      </div>
    </div>
  )
}
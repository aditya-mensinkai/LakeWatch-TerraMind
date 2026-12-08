import { useMemo } from 'react'
import { useApp } from '../../state/AppState'

/**
 * Core open-water fraction over time, drawn from the real series.
 *
 * The shaded band is the 95% block-bootstrap interval, and it only exists for
 * the baseline-fitting window: the held-out table stores no interval, so the
 * line there is drawn WITHOUT a band and the gap is left visible. Drawing a
 * band that does not exist would be the single easiest lie in this app.
 *
 * Regime boundaries come from the BIC change-point analysis, not from eye.
 */
export function OpenWaterCurve({
  height = 90, showBand = true, progress = 1, markDate, compact = false,
}: {
  height?: number
  showBand?: boolean
  /** 0..1, how much of the series to draw. Used by the hero to draw-on. */
  progress?: number
  markDate?: string | null
  compact?: boolean
}) {
  const app = useApp()
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null

  const geom = useMemo(() => {
    if (!ts) return null
    const s = ts.series.filter((r) => r.open_water_frac !== null)
    if (s.length < 2) return null
    const W = 1000
    const H = height
    const pad = { l: 0, r: 0, t: 6, b: 6 }
    const t0 = Date.parse(s[0]!.date + 'T00:00:00Z')
    const t1 = Date.parse(s[s.length - 1]!.date + 'T00:00:00Z')
    const x = (d: string) => ((Date.parse(d + 'T00:00:00Z') - t0) / (t1 - t0)) * (W - pad.l - pad.r) + pad.l
    const y = (v: number) => H - pad.b - v * (H - pad.t - pad.b)
    const upto = Math.max(2, Math.round(s.length * progress))
    const vis = s.slice(0, upto)
    const line = vis.map((r, i) => `${i === 0 ? 'M' : 'L'}${x(r.date).toFixed(1)},${y(r.open_water_frac!).toFixed(1)}`).join(' ')
    const band = vis
      .filter((r) => r.ci_lo !== null && r.ci_hi !== null)
      .map((r) => ({ x: x(r.date), lo: y(r.ci_lo!), hi: y(r.ci_hi!) }))
    let bandPath = ''
    if (showBand && band.length > 1) {
      bandPath =
        band.map((b, i) => `${i === 0 ? 'M' : 'L'}${b.x.toFixed(1)},${b.hi.toFixed(1)}`).join(' ') +
        ' ' +
        [...band].reverse().map((b) => `L${b.x.toFixed(1)},${b.lo.toFixed(1)}`).join(' ') +
        ' Z'
    }
    return { W, H, x, y, line, bandPath, t0, t1, last: vis[vis.length - 1]!, s }
  }, [ts, height, showBand, progress])

  if (!ts || !geom) {
    return (
      <div className="flex items-center justify-center rounded-md border border-dashed border-white/12 p-3">
        <span className="label-instrument">time series not available</span>
      </div>
    )
  }

  const { W, H, x, y, line, bandPath } = geom

  /* regime bands from the frozen contract */
  const regimeSpans: { label: string; from: string; to: string; tone: string }[] = [
    { label: 'R1 open water', from: '2017-10-01', to: '2019-09-30', tone: 'rgba(53,214,234,0.10)' },
    { label: 'R2 transition', from: '2019-10-01', to: '2020-09-30', tone: 'rgba(240,169,59,0.12)' },
    { label: 'R3 vegetation-like', from: '2020-10-01', to: '2023-09-30', tone: 'rgba(111,170,41,0.14)' },
    { label: 'R4 partial return', from: '2023-10-01', to: '2024-09-30', tone: 'rgba(53,214,234,0.08)' },
  ]

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      className="block w-full"
      style={{ height }}
      role="img"
      aria-label="Core open-water fraction over time"
      data-curve="open-water"
    >
      {regimeSpans.map((r) => (
        <rect
          key={r.label}
          x={x(r.from)} y={0}
          width={Math.max(0, x(r.to) - x(r.from))} height={H}
          fill={r.tone}
        />
      ))}
      {bandPath ? <path d={bandPath} fill="rgba(53,214,234,0.20)" /> : null}
      <path d={line} fill="none" stroke="var(--color-water-300)" strokeWidth={compact ? 2 : 2.4} vectorEffect="non-scaling-stroke" />
      {/* held-out marker */}
      <line
        x1={x('2024-10-01')} x2={x('2024-10-01')} y1={0} y2={H}
        stroke="rgba(255,61,139,0.55)" strokeWidth={1}
        strokeDasharray="3 3" vectorEffect="non-scaling-stroke"
      />
      {markDate ? (
        <>
          <line
            x1={x(markDate)} x2={x(markDate)} y1={0} y2={H}
            stroke="rgba(255,255,255,0.75)" strokeWidth={1.5} vectorEffect="non-scaling-stroke"
          />
          <circle
            cx={x(markDate)} cy={y(geom.s[Math.min(geom.s.length - 1, Math.max(0, geom.s.findIndex((r) => r.date >= markDate)))]?.open_water_frac ?? 0)}
            r={3.5} fill="var(--color-ink-950)" stroke="#fff" strokeWidth={1.5}
          />
        </>
      ) : null}
    </svg>
  )
}

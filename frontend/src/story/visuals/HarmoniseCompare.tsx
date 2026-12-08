import { useEffect, useMemo, useState } from 'react'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { Badge } from '../../components/Badge'
import { loadRawJson } from '../../data/load'
import { useApp } from '../../state/AppState'
import { int } from '../../lib/format'

type Harm = {
  schema: string
  rule: string
  threshold_p1_dn: number
  clean_max_p1_dn: number
  offset_min_p1_dn: number
  margin_dn: number
  boundary_date: string
  n_scenes: number
  n_offset_present: number
  n_offset_absent: number
  correction_dn: number
  series: { date: string; p1_red_dn: number; offset_present: boolean; corrected_p1_red_dn: number }[]
  present: { date: string; p1_red_dn: number; corrected_p1_red_dn: number; dark_frac: number }[]
}

/**
 * S3: harmonisation.
 *
 * A processing-baseline change in early 2022 added a +1000 DN offset to a
 * minority of scenes. Left uncorrected, those scenes read as if the water were
 * bright, which would fake a change. The rule detects them from the data
 * itself because the metadata is internally inconsistent (Phase 3 §2.1).
 *
 * The chart is a strip of every scene's 1st-percentile red DN. The two clusters
 * are visible and do not overlap: clean scenes top out at 902 DN, offset scenes
 * start at 1199 DN, and the rule's threshold of 1000 sits in the 297 DN gap.
 * That gap is the whole argument.
 */
export function HarmoniseCompare() {
  const app = useApp()
  const [harm, setHarm] = useState<Harm | null>(null)
  const [err, setErr] = useState<string | null>(null)

  /* Which bands the imagery is made of. Read from imagery/index.json rather than
     written into this file, so the two can never disagree. */
  const im = app.bundle?.imagery.status === 'ok' ? app.bundle.imagery.data : null

  useEffect(() => {
    loadRawJson<Harm>('harmonisation.json').then(setHarm).catch((e) => setErr(String(e)))
  }, [])

  const geom = useMemo(() => {
    if (!harm) return null
    const W = 1000, H = 150
    const pad = { l: 34, r: 8, t: 10, b: 20 }
    const yMax = Math.max(harm.offset_min_p1_dn, harm.clean_max_p1_dn) + 260
    const x = (i: number) => pad.l + (i / Math.max(1, harm.series.length - 1)) * (W - pad.l - pad.r)
    const y = (v: number) => H - pad.b - (v / yMax) * (H - pad.t - pad.b)
    return { W, H, x, y, yMax }
  }, [harm])

  if (err) return <div className="panel p-4 text-sm text-drift-300">{err}</div>
  if (!harm || !geom) return <div className="panel p-4"><span className="label-instrument">loading harmonisation&hellip;</span></div>

  const { W, H, x, y, yMax } = geom

  return (
    <div className="flex flex-col gap-3">
      <div className="panel p-3">
        <div className="flex items-baseline justify-between gap-2">
          <span className="label-instrument">1st-percentile red DN, every usable scene</span>
          <span className="value-data text-2xs text-ink-300">
            threshold {int(harm.threshold_p1_dn)} DN &middot; gap {int(harm.margin_dn)} DN
          </span>
        </div>

        <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 block w-full" role="img"
          aria-label={`Every scene's first-percentile red DN. ${harm.n_offset_absent} scenes below the threshold, ${harm.n_offset_present} above.`}>
          {/* threshold band */}
          <rect x={0} y={y(harm.offset_min_p1_dn)} width={W} height={Math.max(1, y(harm.clean_max_p1_dn) - y(harm.offset_min_p1_dn))}
            fill="rgba(240,169,59,0.14)" />
          {[0, 500, 1000, 1500, 2000].filter((v) => v <= yMax).map((v) => (
            <g key={v}>
              <line x1={0} x2={W} y1={y(v)} y2={y(v)} stroke="rgba(255,255,255,0.07)" strokeWidth={0.7} />
              <text x={2} y={y(v) + 3} fontSize="9" fill="#5d7484" fontFamily="var(--font-mono)">{v}</text>
            </g>
          ))}
          <line x1={0} x2={W} y1={y(harm.threshold_p1_dn)} y2={y(harm.threshold_p1_dn)}
            stroke="rgba(240,169,59,0.9)" strokeWidth={1.4} strokeDasharray="5 4" />
          <text x={W - 4} y={y(harm.threshold_p1_dn) - 4} textAnchor="end" fontSize="9" fill="#f7c877" fontFamily="var(--font-mono)">
            threshold 1000 DN
          </text>

          {harm.series.map((s, i) => (
            <circle
              key={`${s.date}-${i}`}
              cx={x(i)} cy={y(s.p1_red_dn)}
              r={s.offset_present ? 3.4 : 2.2}
              fill={s.offset_present ? '#ff3d8b' : '#35d6ea'}
              fillOpacity={s.offset_present ? 1 : 0.6}
            />
          ))}
        </svg>

        <div className="mt-1 flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-water-300" /><span className="text-2xs text-ink-200">{harm.n_offset_absent} scenes, offset absent</span></span>
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-drift-400" /><span className="text-2xs text-ink-200">{harm.n_offset_present} scenes, offset present</span></span>
          <Badge kind="real">Real data</Badge>
          <ProvenanceChip metric="bands" label="band source" />
        </div>

        {/* The band is stated on screen, not left behind a hover. This chart is
            one band's 1st percentile, and "which band" is the difference between
            a number a reader can interpret and a number they cannot. */}
        {im ? (
          <p className="mt-2 text-2xs leading-relaxed text-ink-300" data-band-note>
            <span className="text-ink-100">This chart is the red band.</span> The scenes are
            rendered true colour from <span className="value-data text-water-200">{im.true_colour}</span>
            {' '}(red, green, blue) and false colour from{' '}
            <span className="value-data text-drift-300">{im.false_colour}</span>. The 1st percentile
            is taken per scene over the lake polygon, so one bright cloud edge cannot move it.
          </p>
        ) : null}
      </div>

      <div className="panel p-3">
        <div className="label-instrument">
          the {harm.n_offset_present} affected scenes, before and after the {harm.correction_dn} DN correction
        </div>
        <div className="mt-2 space-y-1.5">
          {harm.present.map((p) => (
            <div key={p.date} className="flex items-center gap-2">
              <span className="value-data w-20 shrink-0 text-2xs text-ink-300">{p.date}</span>
              <div className="relative h-4 flex-1 overflow-hidden rounded-xs bg-white/4">
                <span className="absolute inset-y-0 left-0 bg-drift-400/70"
                  style={{ width: `${Math.min(100, (p.p1_red_dn / 1500) * 100)}%` }} />
                <span className="absolute inset-y-0 left-0 bg-water-400"
                  style={{ width: `${Math.min(100, (p.corrected_p1_red_dn / 1500) * 100)}%` }} />
              </div>
              <span className="value-data w-28 shrink-0 text-right text-2xs text-ink-200">
                {int(p.p1_red_dn)} &rarr; {int(p.corrected_p1_red_dn)}
              </span>
            </div>
          ))}
        </div>
        <p className="mt-2 text-2xs leading-relaxed text-ink-300">
          Dark pixels (red &lt; 500 DN) in these four scenes: {harm.present.map((p) => p.dark_frac).join(', ')} &mdash;
          the +1000 DN shift had lifted every pixel above the dark-water floor. Subtracting it
          restores values consistent with the other {harm.n_offset_absent} scenes.
        </p>
      </div>

      <p className="text-xs leading-relaxed text-ink-300">
        One sentence: <span className="text-ink-100">a 2022 processing change added a
        +1000 DN offset to a few scenes, and the pipeline detects and removes it from the pixels
        themselves, because the metadata contradicts itself.</span>
      </p>
    </div>
  )
}
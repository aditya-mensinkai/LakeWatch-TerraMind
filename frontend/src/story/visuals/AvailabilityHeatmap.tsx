import { useMemo } from 'react'
import { useApp } from '../../state/AppState'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { cividis } from '../../lib/color'

const MONTHS = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']

/**
 * S2: monthly usable-scene availability.
 *
 * Each cell counts ACCEPTED scenes (baseline + alert tier) for that month. The
 * summer and monsoon gaps are the reason the pipeline descopes the monsoon:
 * an alarm in July cannot be calibrated against a threshold it never saw.
 *
 * Rejected scenes are counted separately and shown on hover, so a cell is never
 * silently "zero": it is either zero AND no scenes existed, or zero AND
 * everything was rejected.
 */
export function AvailabilityHeatmap() {
  const app = useApp()
  const scenes = app.bundle?.scenes.status === 'ok' ? app.bundle.scenes.data : null

  const { years, cells, max, totals } = useMemo(() => {
    if (!scenes) return { years: [], cells: new Map<string, { acc: number; rej: number }>(), max: 1, totals: { acc: 0, rej: 0 } }
    const map = new Map<string, { acc: number; rej: number }>()
    let acc = 0, rej = 0
    for (const s of scenes.scenes) {
      const y = s.date.slice(0, 4)
      const m = s.date.slice(5, 7)
      const k = `${y}-${m}`
      const cur = map.get(k) ?? { acc: 0, rej: 0 }
      if (s.qc_status.startsWith('ACCEPT')) { cur.acc += 1; acc += 1 } else { cur.rej += 1; rej += 1 }
      map.set(k, cur)
    }
    const ys = [...new Set(scenes.scenes.map((s) => s.date.slice(0, 4)))].sort()
    const mx = Math.max(1, ...[...map.values()].map((v) => v.acc))
    return { years: ys, cells: map, max: mx, totals: { acc, rej } }
  }, [scenes])

  if (!scenes) {
    return <div className="panel p-4"><span className="label-instrument">availability unavailable</span></div>
  }

  return (
    <div className="panel p-3">
      <div className="flex items-baseline justify-between gap-2">
        <span className="label-instrument">usable scenes per month</span>
        <span className="value-data text-2xs text-ink-300">
          {totals.acc} accepted &middot; {totals.rej} rejected
        </span>
      </div>

      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[360px] border-separate border-spacing-[2px]">
          <thead>
            <tr>
              <th scope="col" className="sr-only">Year</th>
              {MONTHS.map((m, i) => (
                <th key={i} scope="col" className="label-instrument pb-1 text-center">{m}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {years.map((y) => (
              <tr key={y}>
                <th scope="row" className="value-data pr-1 text-right text-2xs text-ink-300">{y}</th>
                {MONTHS.map((_, i) => {
                  const mm = String(i + 1).padStart(2, '0')
                  const c = cells.get(`${y}-${mm}`) ?? { acc: 0, rej: 0 }
                  const t = c.acc === 0 ? 0 : 0.18 + 0.82 * (c.acc / max)
                  return (
                    <td key={i} className="p-0">
                      <span
                        className="block h-4 w-full rounded-xs ring-1 ring-inset ring-white/8"
                        style={{ background: c.acc === 0 ? 'rgba(255,255,255,0.035)' : cividis(t) }}
                        title={`${y}-${mm}: ${c.acc} accepted, ${c.rej} rejected`}
                        aria-label={`${y} month ${i + 1}: ${c.acc} accepted, ${c.rej} rejected`}
                      >
                        {c.rej > 0 && c.acc === 0 ? (
                          <span className="sr-only">all rejected</span>
                        ) : null}
                      </span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-6 rounded-xs" style={{ background: `linear-gradient(90deg, ${cividis(0.18)}, ${cividis(1)})` }} />
          <span className="text-2xs text-ink-300">fewer &rarr; more accepted scenes</span>
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-xs bg-white/5 ring-1 ring-inset ring-white/8" />
          <span className="text-2xs text-ink-300">no accepted scene</span>
        </span>
        <ProvenanceChip metric="availability" />
        <span className="text-2xs text-ink-400">hover a cell for accepted / rejected counts</span>
      </div>
    </div>
  )
}
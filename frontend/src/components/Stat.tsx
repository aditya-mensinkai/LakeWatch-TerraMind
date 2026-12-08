import type { ReactNode } from 'react'
import { ProvenanceChip } from './ProvenanceChip'
import { Badge } from './Badge'
import { DASH } from '../lib/format'

/**
 * A statistic with its provenance.
 *
 * `metric` is a key in provenance.json. It is REQUIRED: this component cannot
 * render a number without a resolvable source, which is what stops an
 * unlabelled figure from creeping into the UI.
 */
export function Stat({
  label, value, unit, interval, metric, hint, badge, tone = 'default',
}: {
  label: string
  value: ReactNode
  unit?: string
  interval?: [number | null, number | null] | null
  metric: string
  hint?: ReactNode
  badge?: ReactNode
  tone?: 'default' | 'water' | 'veg' | 'drift' | 'caution'
}) {
  const toneClass = {
    default: 'text-ink-050',
    water: 'text-water-300',
    veg: 'text-veg-400',
    drift: 'text-drift-400',
    caution: 'text-caution-400',
  }[tone]

  const isEmpty = value === null || value === undefined || value === DASH

  return (
    <div className="flex min-w-0 flex-col gap-1" data-stat={metric}>
      <div className="label-instrument">{label}</div>
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className={`value-data text-2xl leading-none ${isEmpty ? 'text-ink-400' : toneClass}`}>
          {isEmpty ? DASH : value}
        </span>
        {unit ? <span className="text-xs text-ink-300">{unit}</span> : null}
      </div>
      {interval && interval[0] !== null && interval[1] !== null ? (
        <div className="value-data text-2xs text-ink-300">
          95% interval {(interval[0] * 100).toFixed(0)}%&ndash;{(interval[1] * 100).toFixed(0)}%
        </div>
      ) : null}
      {hint ? <div className="text-xs leading-snug text-ink-300">{hint}</div> : null}
      <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
        <ProvenanceChip metric={metric} />
        {badge}
      </div>
    </div>
  )
}

/** A large headline figure, used on the hero and in the trust panel. */
export function BigStat({
  label, value, sub, tone = 'default',
}: {
  label: string
  value: ReactNode
  sub?: ReactNode
  tone?: 'default' | 'water' | 'veg' | 'drift' | 'caution'
}) {
  const toneClass = {
    default: 'text-ink-050',
    water: 'text-water-300',
    veg: 'text-veg-400',
    drift: 'text-drift-400',
    caution: 'text-caution-400',
  }[tone]
  return (
    <div>
      <div className="label-instrument">{label}</div>
      <div className={`value-data mt-1 text-4xl leading-none ${toneClass}`}>{value}</div>
      {sub ? <div className="mt-1 text-xs text-ink-300">{sub}</div> : null}
    </div>
  )
}

export { Badge }

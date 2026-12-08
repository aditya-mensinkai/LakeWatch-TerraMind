import { cividisRamp } from '../lib/color'
import { Badge } from './Badge'

export type LegendItem = { color: string; label: string; title?: string }

export function LegendBar({
  title, items, className = '', schematic = false,
}: {
  title: string
  items: LegendItem[]
  className?: string
  schematic?: boolean
}) {
  return (
    <div className={`flex flex-wrap items-center gap-x-4 gap-y-2 ${className}`} data-legend={title}>
      <span className="label-instrument">{title}</span>
      {schematic ? <Badge kind="schematic" /> : null}
      <ul className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        {items.map((it) => (
          <li key={it.label} className="flex items-center gap-1.5" title={it.title}>
            <span
              aria-hidden
              className="inline-block h-2.5 w-2.5 rounded-xs ring-1 ring-inset ring-white/20"
              style={{ background: it.color }}
            />
            <span className="text-xs text-ink-200">{it.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * A continuous ramp legend with explicit end labels and optional threshold
 * ticks. `stops` is the colour list; thresholds are drawn as labelled markers
 * so a viewer can see where the pipeline's declared cut sits on the scale.
 */
export function RampLegend({
  title, min, max, unit = '', thresholds = [], className = '', gradientFrom = 'cividis',
}: {
  title: string
  min: number
  max: number
  unit?: string
  thresholds?: { value: number; label: string; color?: string }[]
  className?: string
  gradientFrom?: 'cividis'
}) {
  const ramp = gradientFrom === 'cividis' ? cividisRamp(24) : cividisRamp(24)
  const pctOf = (v: number) => `${((v - min) / (max - min)) * 100}%`
  return (
    <div className={className} data-legend={title}>
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <span className="label-instrument">{title}</span>
        <span className="value-data text-2xs text-ink-300">
          {min.toFixed(2)} &ndash; {max.toFixed(2)} {unit}
        </span>
      </div>
      <div className="relative h-3 w-full overflow-hidden rounded-xs ring-1 ring-inset ring-white/12">
        <div
          className="h-full w-full"
          style={{ background: `linear-gradient(90deg, ${ramp.join(', ')})` }}
        />
        {thresholds.map((th) => (
          <span
            key={th.label}
            aria-hidden
            className="absolute inset-y-0 w-[2px] bg-ink-950/80"
            style={{ left: pctOf(th.value) }}
          />
        ))}
      </div>
      <div className="relative mt-1 h-4">
        {thresholds.map((th) => (
          <span
            key={th.label}
            className="absolute -translate-x-1/2 whitespace-nowrap text-2xs"
            style={{ left: pctOf(th.value), color: th.color ?? 'var(--color-ink-200)' }}
          >
            {th.label}
          </span>
        ))}
      </div>
    </div>
  )
}

/** Small inline swatch, for tables and lists. */
export function Swatch({ color, title }: { color: string; title?: string }) {
  return (
    <span
      aria-hidden
      title={title}
      className="inline-block h-2.5 w-2.5 shrink-0 rounded-xs ring-1 ring-inset ring-white/20"
      style={{ background: color }}
    />
  )
}

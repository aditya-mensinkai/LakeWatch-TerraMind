import type { ReactNode } from 'react'

export type CalloutTone = 'info' | 'caution' | 'limit' | 'good'

const TONE: Record<CalloutTone, { bar: string; label: string; eyebrow: string }> = {
  info: { bar: 'bg-water-400', label: 'text-water-200', eyebrow: 'Note' },
  caution: { bar: 'bg-caution-400', label: 'text-caution-300', eyebrow: 'Caution' },
  limit: { bar: 'bg-drift-400', label: 'text-drift-300', eyebrow: 'Limit' },
  good: { bar: 'bg-veg-400', label: 'text-veg-300', eyebrow: 'Verified' },
}

/**
 * A callout with an accent bar. Used for the honesty statements, where the
 * wording matters more than the styling, so the text is never truncated.
 */
export function Callout({
  tone = 'info', title, children, eyebrow, className = '',
}: {
  tone?: CalloutTone
  title?: ReactNode
  eyebrow?: ReactNode
  children: ReactNode
  className?: string
}) {
  const t = TONE[tone]
  return (
    <aside
      className={`relative overflow-hidden rounded-md border border-white/8 bg-white/2 py-3 pl-4 pr-3 ${className}`}
      data-callout={tone}
    >
      <span aria-hidden className={`absolute inset-y-0 left-0 w-[3px] ${t.bar}`} />
      <div className={`label-instrument mb-1 ${t.label}`}>{eyebrow ?? t.eyebrow}</div>
      {title ? <div className="text-sm font-semibold text-ink-050">{title}</div> : null}
      <div className="text-sm leading-relaxed text-ink-200">{children}</div>
    </aside>
  )
}

/** For a file that the UI wanted and the pipeline never produced. */
export function MissingData({
  what, why, source, className = '',
}: {
  what: string
  why: string
  source?: string
  className?: string
}) {
  return (
    <div
      className={`flex flex-col gap-1 rounded-md border border-dashed border-drift-400/40 bg-drift-400/5 p-4 ${className}`}
      data-missing={what}
    >
      <div className="label-instrument text-drift-300">Data not exported</div>
      <div className="text-sm font-semibold text-ink-050">{what}</div>
      <p className="text-sm leading-relaxed text-ink-200">{why}</p>
      {source ? (
        <p className="value-data text-2xs text-ink-300">checked: {source}</p>
      ) : null}
    </div>
  )
}

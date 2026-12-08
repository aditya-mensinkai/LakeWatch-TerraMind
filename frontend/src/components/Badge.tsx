import type { ReactNode } from 'react'

/**
 * The three kinds the brief requires, plus UNKNOWN for measured-but-unknown.
 *
 * These are not decoration. Every visual in the app that is not built from a
 * real exported value must carry SCHEMATIC; every sample alert must carry
 * ILLUSTRATIVE REPLAY, NOT VALIDATION.
 */
export type BadgeKind = 'real' | 'schematic' | 'illustrative' | 'unknown'

const CLASS: Record<BadgeKind, string> = {
  real: 'badge-real',
  schematic: 'badge-schematic',
  illustrative: 'badge-illustrative',
  unknown: 'badge-unknown',
}

const TEXT: Record<BadgeKind, string> = {
  real: 'Real data',
  schematic: 'Schematic',
  illustrative: 'Illustrative replay, not validation',
  unknown: 'Unknown',
}

export function Badge({
  kind, children, title, className = '',
}: {
  kind: BadgeKind
  children?: ReactNode
  title?: string
  className?: string
}) {
  return (
    <span
      className={`chip ${CLASS[kind]} ${className}`}
      data-badge={kind}
      title={title}
    >
      {children ?? TEXT[kind]}
    </span>
  )
}

/** Short form for dense rows, with the full wording in the tooltip. */
export function BadgeShort({ kind, label }: { kind: BadgeKind; label: string }) {
  return (
    <span className={`chip ${CLASS[kind]}`} data-badge={kind} title={TEXT[kind]}>
      {label}
    </span>
  )
}

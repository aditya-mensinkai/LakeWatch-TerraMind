import type { CSSProperties, ReactNode } from 'react'

export function Panel({
  children, className = '', solid = false, as: As = 'section', style, ...rest
}: {
  children: ReactNode
  className?: string
  solid?: boolean
  as?: 'section' | 'div' | 'article' | 'aside'
  style?: CSSProperties
} & Record<string, unknown>) {
  return (
    <As className={`panel ${solid ? 'panel-solid' : ''} ${className}`} style={style} {...rest}>
      {children}
    </As>
  )
}

export function PanelHeader({
  eyebrow, title, right, className = '',
}: {
  eyebrow?: ReactNode
  title: ReactNode
  right?: ReactNode
  className?: string
}) {
  return (
    <header className={`flex items-start justify-between gap-4 ${className}`}>
      <div className="min-w-0">
        {eyebrow ? <div className="label-instrument mb-1">{eyebrow}</div> : null}
        <h3 className="text-lg text-ink-050">{title}</h3>
      </div>
      {right ? <div className="shrink-0 flex items-center gap-2">{right}</div> : null}
    </header>
  )
}

export function PanelBody({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`mt-4 ${className}`}>{children}</div>
}

/** A grid of panels that collapses to one column on a phone. */
export function PanelGrid({
  children, cols = 2, className = '',
}: {
  children: ReactNode
  cols?: 2 | 3 | 4
  className?: string
}) {
  const map = {
    2: 'md:grid-cols-2',
    3: 'md:grid-cols-2 xl:grid-cols-3',
    4: 'sm:grid-cols-2 xl:grid-cols-4',
  } as const
  return <div className={`grid grid-cols-1 ${map[cols]} gap-4 ${className}`}>{children}</div>
}

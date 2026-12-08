import type { ReactNode } from 'react'
import type { LoadState } from '../data/load'

/**
 * Renders a loading state, a validation-failure state, or the children.
 *
 * A schema failure is shown as a real screen because the brief requires the
 * app to fail visibly when data is missing rather than render a blank or a
 * guessed value.
 */
export function DataGate<T>({
  state, children, what,
}: {
  state: LoadState<T>
  children: (data: T) => ReactNode
  what: string
}) {
  if (state.status === 'loading') {
    return (
      <div className="panel flex items-center gap-3 p-6" role="status" aria-live="polite">
        <span className="h-2 w-2 animate-pulse rounded-full bg-water-300" />
        <span className="label-instrument">Loading {what}&hellip;</span>
      </div>
    )
  }
  if (state.status === 'error') {
    return (
      <div className="panel border-drift-400/40 p-6" role="alert" data-dataerror={what}>
        <div className="label-instrument text-drift-300">Data error &middot; {what}</div>
        <p className="mt-2 text-sm leading-relaxed text-ink-100">{state.message}</p>
        <p className="mt-3 text-xs leading-relaxed text-ink-300">
          The application refuses to render a number it cannot trace to a file. Regenerate the
          exports with <code className="value-data text-water-200">npm run data:export</code>, or
          serve the folder over http so the browser may read{' '}
          <code className="value-data text-water-200">data/</code>.
        </p>
      </div>
    )
  }
  return <>{children(state.data)}</>
}

/** Safety net for a runtime exception inside a panel. */
export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-md border border-caution-400/40 bg-caution-400/5 p-3 text-xs text-caution-200">
      {children}
    </div>
  )
}

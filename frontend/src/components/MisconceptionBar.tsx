import { useState } from 'react'
import { useApp } from '../state/AppState'

/**
 * A permanent, quiet strip carrying the four things a viewer is most likely to
 * get wrong about this demo. It is dismissible so it never blocks the work, but
 * it is on by default and it never claims more than the files support.
 *
 * These are the claims a judge will otherwise assume are true:
 *   1. that the system is validated      -> no ground truth exists
 *   2. that a backtest passed            -> Phase 10 is NOT READY
 *   3. that "hyacinth" was detected      -> only "vegetation-like cover"
 *   4. that this is operational          -> it demonstrates, it does not monitor
 */
export function MisconceptionBar() {
  const app = useApp()
  const [open, setOpen] = useState(true)
  const limits = app.bundle?.limits

  const items = [
    { k: 'No ground truth', v: 'accuracy, precision, recall and lead time are UNKNOWN' },
    { k: 'Backtest verdict', v: 'NOT READY — a silence defect was found, fixed and not yet forward-validated' },
    { k: 'Wording', v: 'the lake reads as "vegetation-like cover"; no cause is observed and "hyacinth" is not claimed' },
    { k: 'This app', v: 'explains and demonstrates; it is not connected to a live feed and sends nothing' },
  ]

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="w-full border-b border-white/8 bg-ink-900/60 px-4 py-1 text-left text-2xs text-ink-300 hover:text-ink-100 sm:px-6"
      >
        <span className="label-instrument">show what this demo does not claim</span>
      </button>
    )
  }

  return (
    <aside
      className="border-b border-white/8 bg-ink-900/70"
      aria-label="What this demonstration does not claim"
      data-misconception-bar
    >
      <div className="mx-auto flex max-w-[1600px] items-start gap-4 px-4 py-2 sm:px-6">
        <ul className="grid flex-1 grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2 xl:grid-cols-4">
          {items.map((it) => (
            <li key={it.k} className="flex min-w-0 items-baseline gap-2">
              <span className="label-instrument shrink-0 text-drift-300">{it.k}</span>
              <span className="text-2xs leading-snug text-ink-200">{it.v}</span>
            </li>
          ))}
        </ul>
        <button
          type="button"
          onClick={() => setOpen(false)}
          aria-label="Hide this notice"
          className="shrink-0 rounded-xs px-1.5 text-ink-400 hover:text-ink-100"
        >
          &times;
        </button>
      </div>
      {limits && limits.status === 'ok' ? (
        <span className="sr-only" data-limits-loaded="true">
          phase 10 verdict: {limits.data.verdict_phase10}; phase 11 verdict: {limits.data.verdict_phase11}
        </span>
      ) : null}
    </aside>
  )
}

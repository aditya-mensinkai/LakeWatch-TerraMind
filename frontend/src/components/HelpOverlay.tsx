import { useEffect, useRef } from 'react'

const KEYS: { k: string; what: string }[] = [
  { k: 'J', what: 'Judge mode: a three-minute guided run' },
  { k: '← →', what: 'Step one observation, or one stage in judge mode' },
  { k: 'P', what: 'Pause or resume playback' },
  { k: 'C', what: 'Toggle captions' },
  { k: 'F', what: 'Fullscreen' },
  { k: 'R', what: 'Reset to the first observation' },
  { k: '1 2 3 4', what: 'Story, Explorer, Trust, Roadmap' },
  { k: '?', what: 'This help' },
  { k: 'Esc', what: 'Close overlays' },
]

const MOUSE: { k: string; what: string }[] = [
  { k: 'Drag the scrubber', what: 'Scrub the timeline; ticks are real observation dates' },
  { k: 'Click a token', what: 'Open its inspector: drift history, indices, baseline neighbours' },
  { k: 'Hover a metric', what: 'Show the file and field the number came from' },
  { k: 'Brush the scatter', what: 'Highlight the matching tokens on the map, and back' },
]

export function HelpOverlay({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ref.current?.focus()
  }, [])

  return (
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-ink-950/85 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="help-title"
      onClick={onClose}
    >
      <div
        ref={ref}
        tabIndex={-1}
        className="panel panel-solid max-h-[85vh] w-full max-w-3xl overflow-auto p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="label-instrument">Presenter controls</div>
            <h2 id="help-title" className="mt-1 text-xl text-ink-050">
              Keyboard and pointer
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-white/10 px-2.5 py-1 text-xs text-ink-200 hover:border-water-400/50 hover:text-water-200"
          >
            Close (Esc)
          </button>
        </div>

        <div className="mt-6 grid gap-8 sm:grid-cols-2">
          <section>
            <h3 className="label-instrument mb-2">Keys</h3>
            <dl className="space-y-1.5">
              {KEYS.map((r) => (
                <div key={r.k} className="flex items-baseline gap-3">
                  <dt className="value-data w-20 shrink-0 rounded-xs border border-white/10 bg-white/4 px-1.5 py-0.5 text-center text-2xs text-water-200">
                    {r.k}
                  </dt>
                  <dd className="text-xs text-ink-200">{r.what}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section>
            <h3 className="label-instrument mb-2">Pointer</h3>
            <dl className="space-y-1.5">
              {MOUSE.map((r) => (
                <div key={r.k}>
                  <dt className="text-xs font-semibold text-ink-100">{r.k}</dt>
                  <dd className="text-xs text-ink-300">{r.what}</dd>
                </div>
              ))}
            </dl>
          </section>
        </div>

        <p className="mt-6 border-t border-white/8 pt-4 text-xs leading-relaxed text-ink-300">
          Reduced motion is respected: if your system asks for it, the time-lapse advances
          without cross-fading and every entrance animation is skipped. You can override this in
          the Explorer&rsquo;s display panel.
        </p>
      </div>
    </div>
  )
}

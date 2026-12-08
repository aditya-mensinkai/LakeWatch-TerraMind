import { useApp, type View } from '../state/AppState'
import { STAGES } from '../story/stages'

const VIEWS: { id: View; label: string; key: string }[] = [
  { id: 'story', label: 'Story', key: '1' },
  { id: 'explorer', label: 'Explorer', key: '2' },
  { id: 'trust', label: 'Trust', key: '3' },
  { id: 'roadmap', label: 'Roadmap', key: '4' },
]

/**
 * Header: wordmark, view tabs, and the pipeline spine.
 *
 * The spine is the app's structural motif. In story mode the active stage
 * lights up as the viewer scrolls, which is how a non-specialist keeps their
 * place in a ten-step pipeline.
 */
export function AppHeader({ onHelp }: { onHelp: () => void }) {
  const app = useApp()
  const stageIndex = app.stageIndex

  return (
    <header className="sticky top-0 z-30 border-b border-white/8 bg-ink-950/80 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1600px] items-center gap-4 px-4 py-2.5 sm:px-6">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <span className="font-display text-base font-semibold tracking-tight text-ink-050">
            LakeWatch
          </span>
          <span className="hidden text-xs text-ink-300 sm:inline">
            Bellandur &middot; Bengaluru
          </span>
        </div>

        <nav aria-label="Views" className="ml-auto flex items-center gap-1">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => app.setView(v.id)}
              aria-current={app.view === v.id ? 'page' : undefined}
              className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                app.view === v.id
                  ? 'bg-water-400/15 text-water-200'
                  : 'text-ink-200 hover:bg-white/5 hover:text-ink-050'
              }`}
              title={`${v.label} (${v.key})`}
            >
              {v.label}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => app.setJudge(!app.judge)}
            aria-pressed={app.judge}
            className={`rounded-md border px-2.5 py-1.5 text-xs transition-colors ${
              app.judge
                ? 'border-drift-400/60 bg-drift-400/15 text-drift-300'
                : 'border-white/10 text-ink-200 hover:border-water-400/50 hover:text-water-200'
            }`}
            title="Judge mode: a three-minute guided run (J)"
          >
            Judge mode
          </button>
          <button
            type="button"
            onClick={onHelp}
            aria-label="Keyboard help"
            className="flex h-8 w-8 items-center justify-center rounded-md border border-white/10 text-ink-200 hover:border-water-400/50 hover:text-water-200"
            title="Help (?)"
          >
            ?
          </button>
        </div>
      </div>

      {/* the pipeline spine */}
      <div className="border-t border-white/6 bg-ink-950/60">
        <ol
          className="mx-auto flex max-w-[1600px] items-center gap-0 overflow-x-auto px-4 no-scrollbar sm:px-6"
          aria-label="Pipeline stages"
        >
          {STAGES.map((s, i) => {
            const active = i === stageIndex
            const past = stageIndex > -1 && i < stageIndex
            return (
              <li key={s.id} className="flex shrink-0 items-center">
                <span
                  className={`flex items-center gap-1.5 px-2 py-1.5 text-2xs whitespace-nowrap transition-colors ${
                    active
                      ? 'text-water-200'
                      : past
                        ? 'text-ink-200'
                        : 'text-ink-400'
                  }`}
                  aria-current={active ? 'step' : undefined}
                  title={s.caption}
                >
                  <span
                    aria-hidden
                    className={`h-1.5 w-1.5 rounded-full transition-all ${
                      active
                        ? 'bg-water-300 shadow-glow-water'
                        : past
                          ? 'bg-ink-300'
                          : 'bg-ink-600'
                    }`}
                  />
                  <span className="font-mono uppercase tracking-wider">{s.label}</span>
                </span>
                {i < STAGES.length - 1 ? (
                  <span aria-hidden className="h-px w-3 bg-ink-600 sm:w-5" />
                ) : null}
              </li>
            )
          })}
        </ol>
      </div>
    </header>
  )
}

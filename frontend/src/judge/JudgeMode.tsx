import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../state/AppState'

type Beat = {
  id: string
  seconds: number
  /** narration, shown in the caption bar */
  captions: string[]
  run: (api: BeatApi) => void
}

type BeatApi = {
  setView: (v: 'story' | 'explorer' | 'trust' | 'roadmap') => void
  scrollTo: (id: string) => void
  setDate: (d: string) => void
}

/**
 * Judge mode: a three-minute guided run.
 *
 * Five moments, auto-advancing, with a caption bar the presenter can narrate
 * over. Every moment is the same real content the free exploration uses -- this
 * is a camera path through the app, not a separate deck, so nothing shown here
 * can be more flattering than the app itself.
 *
 * Pause (P or the button), skip forward/back, and close (Esc) all work. The
 * captions can be turned off with C; the beats still advance.
 */
export function JudgeMode() {
  const app = useApp()
  const [beatIndex, setBeatIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const timer = useRef<number | null>(null)

  /* the captions quote counts, so the counts are read from alerts/index.json
     rather than typed into a string. If the payload changes, the narration
     changes with it. */
  const replay = app.bundle?.alerts.status === 'ok' ? app.bundle.alerts.data.heldout_replay : null
  const driftAlerts = replay
    ? (replay.alerts as { rule_id: string }[]).filter((a) => a.rule_id === 'R-12').length
    : null
  const allAlerts = replay ? replay.n_alerts : null

  const api: BeatApi = useMemo(() => ({
    setView: app.setView,
    scrollTo: (id) => {
      const el = document.getElementById(`section-${id}`)
      el?.scrollIntoView({ behavior: app.reduced ? 'auto' : 'smooth', block: 'start' })
    },
    setDate: (d) => {
      const i = app.dates.indexOf(d)
      if (i >= 0) app.setDateIndex(i)
    },
  }), [app])

  const beats: Beat[] = useMemo(() => [
    {
      id: 'timelapse', seconds: 45,
      captions: [
        'Nine years of Bellandur, from Sentinel-2. Watch the water go.',
        'This is not a simulation. Each frame is a real pass the pipeline found and kept.',
      ],
      run: (a) => { a.setView('story'); a.scrollTo('S0') },
    },
    {
      id: 'pipeline', seconds: 45,
      captions: [
        'Search, quality control, harmonisation, a fixed grid, a frozen model, and drift.',
        'Most passes are thrown away for cloud. What remains is cut into 160 metre cells.',
      ],
      run: (a) => { a.setView('story'); a.scrollTo('S2') },
    },
    {
      id: 'drift', seconds: 35,
      captions: [
        'Each cell compared with a bank of earlier scenes. This is where change shows up first.',
        driftAlerts !== null && allAlerts !== null
          ? `${driftAlerts} of the ${allAlerts} held-out alerts came from drift alone.`
          : 'The held-out alert counts are not exported, so this caption omits them.',
      ],
      run: (a) => {
        a.setView('story'); a.scrollTo('S6'); a.setDate('2019-02-18')
      },
    },
    {
      id: 'alert', seconds: 30,
      captions: [
        'An alert, assembled with its evidence. Plain language first, then the numbers.',
        'These are dry runs. Nothing was sent, and nothing has been validated.',
      ],
      run: (a) => { a.setView('story'); a.scrollTo('S8') },
    },
    {
      id: 'trust', seconds: 35,
      captions: [
        'And the part most demos hide: what we do not know.',
        'No ground truth exists. Accuracy is unknown. Phase 10 says NOT READY, and we agree.',
      ],
      run: (a) => { a.setView('trust'); window.scrollTo({ top: 0, behavior: 'auto' }) },
    },
  ], [driftAlerts, allAlerts])

  /* start the first beat */
  useEffect(() => {
    beats[0]?.run(api)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /* tick */
  useEffect(() => {
    if (paused) return
    timer.current = window.setInterval(() => setElapsed((e) => e + 0.1), 100)
    return () => { if (timer.current) window.clearInterval(timer.current) }
  }, [paused, beatIndex])

  const beat = beats[beatIndex]
  const captionIndex = beat ? Math.min(beat.captions.length - 1, Math.floor((elapsed / beat.seconds) * beat.captions.length)) : 0

  /* advance */
  useEffect(() => {
    if (!beat || paused) return
    if (elapsed >= beat.seconds) {
      if (beatIndex < beats.length - 1) {
        setBeatIndex((i) => i + 1); setElapsed(0)
      } else {
        setPaused(true)
      }
    }
  }, [elapsed, beat, paused, beatIndex, beats.length])

  /* run each beat's action when it becomes current */
  useEffect(() => {
    beats[beatIndex]?.run(api)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [beatIndex])

  /* keys local to judge mode */
  const next = useCallback(() => {
    if (beatIndex < beats.length - 1) { setBeatIndex((i) => i + 1); setElapsed(0) }
  }, [beatIndex, beats.length])
  const prev = useCallback(() => {
    if (beatIndex > 0) { setBeatIndex((i) => i - 1); setElapsed(0) }
  }, [beatIndex])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'p' || e.key === 'P') { e.preventDefault(); setPaused((v) => !v) }
      else if (e.key === 'ArrowRight') { e.preventDefault(); next() }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); prev() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [next, prev])

  const total = beats.reduce((a, b) => a + b.seconds, 0)
  const done = beats.slice(0, beatIndex).reduce((a, b) => a + b.seconds, 0) + Math.min(elapsed, beat?.seconds ?? 0)
  const pct = Math.min(100, (done / total) * 100)

  return (
    <>
      {/* top progress + controls */}
      <div className="fixed inset-x-0 top-0 z-[80] bg-ink-950/90 backdrop-blur-md" data-judge-mode>
        <div className="h-1 w-full bg-white/8">
          <div className="h-full bg-gradient-to-r from-water-400 to-drift-400 transition-[width] duration-150" style={{ width: `${pct}%` }} />
        </div>
        <div className="mx-auto flex max-w-[1600px] items-center gap-3 px-3 py-1.5 sm:px-6">
          <span className="chip badge-illustrative">Judge mode</span>
          <span className="value-data text-2xs text-ink-300">
            {beatIndex + 1}/{beats.length} &middot; {beat?.id}
          </span>
          <div className="ml-auto flex items-center gap-1">
            <button type="button" onClick={prev} disabled={beatIndex === 0}
              className="rounded-md border border-white/10 px-2 py-1 text-2xs text-ink-200 hover:border-water-400/50 disabled:opacity-40">prev</button>
            <button type="button" onClick={() => setPaused((v) => !v)}
              className="rounded-md border border-white/10 px-2 py-1 text-2xs text-ink-200 hover:border-water-400/50">
              {paused ? 'play (P)' : 'pause (P)'}
            </button>
            <button type="button" onClick={next} disabled={beatIndex === beats.length - 1}
              className="rounded-md border border-white/10 px-2 py-1 text-2xs text-ink-200 hover:border-water-400/50 disabled:opacity-40">skip</button>
            <button type="button" onClick={() => app.setJudge(false)}
              className="rounded-md border border-drift-400/50 px-2 py-1 text-2xs text-drift-300 hover:bg-drift-400/10">close (Esc)</button>
          </div>
        </div>
      </div>

      {/* caption bar */}
      {app.captions && beat ? (
        <div className="fixed inset-x-0 bottom-0 z-[80] border-t border-white/10 bg-ink-950/92 backdrop-blur-md">
          <div className="mx-auto max-w-[1100px] px-4 py-3">
            <div className="flex items-start gap-3">
              <span className="value-data shrink-0 rounded-xs bg-drift-400/15 px-1.5 py-0.5 text-2xs text-drift-300">
                {beatIndex + 1}/{beats.length}
              </span>
              <p className="text-sm leading-relaxed text-ink-050" aria-live="polite">
                {beat.captions[captionIndex]}
              </p>
            </div>
            <div className="mt-1.5 flex items-center gap-2">
              {beat.captions.map((_, i) => (
                <span key={i} className={`h-0.5 flex-1 rounded-pill ${i <= captionIndex ? 'bg-water-400' : 'bg-white/10'}`} />
              ))}
              <span className="value-data text-2xs text-ink-400">
                {Math.max(0, Math.round(beat.seconds - elapsed))}s
              </span>
            </div>
          </div>
        </div>
      ) : null}
    </>
  )
}
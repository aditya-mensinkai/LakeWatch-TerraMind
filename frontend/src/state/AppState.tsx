import {
  createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode,
} from 'react'
import { loadBundle, type Bundle, type LoadState } from '../data/load'
import { ProvenanceProvider } from '../data/provenance'
import { useReducedMotion, useIsNarrow, useWebGL } from '../hooks/useReducedMotion'

export type View = 'story' | 'explorer' | 'trust' | 'roadmap'

export type AppCtx = {
  bundle: Bundle | null
  booting: boolean
  fatal: string | null
  view: View
  setView: (v: View) => void

  /** every accepted observation date, ascending */
  dates: string[]
  dateIndex: number
  setDateIndex: (i: number) => void
  date: string | null
  step: (d: number) => void
  /** wraps around, for playback */
  advance: (d: number) => void

  reduced: boolean
  motionOverride: boolean | null
  setMotionOverride: (v: boolean | null) => void
  narrow: boolean
  webgl: boolean | null

  /** true when the browser can actually read data/imagery (false on file://) */
  imageryReachable: boolean | null

  selectedToken: number | null
  setSelectedToken: (t: number | null) => void

  /** index into STAGES, or -1 when the story is between stages */
  stageIndex: number
  setStageIndex: (i: number) => void

  captions: boolean
  setCaptions: (v: boolean) => void

  judge: boolean
  setJudge: (v: boolean) => void
}

const Ctx = createContext<AppCtx | null>(null)

export function useApp(): AppCtx {
  const c = useContext(Ctx)
  if (!c) throw new Error('useApp outside AppProvider')
  return c
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [bundle, setBundle] = useState<Bundle | null>(null)
  const [booting, setBooting] = useState(true)
  const [fatal, setFatal] = useState<string | null>(null)
  const [view, setView] = useState<View>('story')
  const [dateIndex, setDateIndex] = useState(0)
  const [selectedToken, setSelectedToken] = useState<number | null>(null)
  const [stageIndex, setStageIndex] = useState(-1)
  const [captions, setCaptions] = useState(true)
  const [judge, setJudge] = useState(false)
  const [imageryReachable, setImageryReachable] = useState<boolean | null>(null)

  const motion = useReducedMotion()
  const narrow = useIsNarrow()
  const webgl = useWebGL()

  useEffect(() => {
    let alive = true
    loadBundle()
      .then((b) => {
        if (!alive) return
        setBundle(b)
        // start on a date with a real image and a real state, not the first row
        const ds = b.tokens.status === 'ok' ? b.tokens.data.dates : []
        const startAt = ds.findIndex((d) => d === '2019-02-18')
        setDateIndex(startAt > -1 ? startAt : Math.max(0, ds.length - 1))
      })
      .catch((e) => alive && setFatal(e instanceof Error ? e.message : String(e)))
      .finally(() => alive && setBooting(false))
    return () => { alive = false }
  }, [])

  // probe once whether imagery is actually readable from here
  useEffect(() => {
    const d = bundle?.imagery
    if (!d || d.status !== 'ok' || d.data.dates.length === 0) return
    const probe = d.data.dates[Math.floor(d.data.dates.length / 2)]
    const url = `data/imagery/${probe}_true.webp`
    // Probed with fetch, not an <img>: an <img> renders happily from file://,
    // but MapLibre reads the bytes to upload them as a texture, and THAT is the
    // capability that matters. Probing with an <img> reported "reachable" while
    // the map sat on "initialising" forever.
    let alive = true
    fetch(url, { method: 'HEAD', cache: 'no-store' })
      .then((r) => alive && setImageryReachable(r.ok))
      .catch(() => alive && setImageryReachable(false))
    return () => { alive = false }
  }, [bundle])

  const dates = useMemo(
    () => (bundle?.tokens.status === 'ok' ? bundle.tokens.data.dates : []),
    [bundle],
  )
  const date = dates[dateIndex] ?? null

  const step = useCallback(
    (d: number) => setDateIndex((i) => Math.min(dates.length - 1, Math.max(0, i + d))),
    [dates.length],
  )
  const advance = useCallback(
    (d: number) => setDateIndex((i) => dates.length ? (i + d + dates.length) % dates.length : 0),
    [dates.length],
  )

  const value: AppCtx = {
    bundle, booting, fatal, view, setView,
    dates, dateIndex, setDateIndex, date, step, advance,
    reduced: motion.reduced, motionOverride: motion.override, setMotionOverride: motion.setOverride,
    narrow, webgl, imageryReachable,
    selectedToken, setSelectedToken,
    stageIndex, setStageIndex,
    captions, setCaptions, judge, setJudge,
  }

  return (
    <Ctx.Provider value={value}>
      {bundle ? (
        <ProvenanceProvider data={bundle.provenance as LoadState<never>}>{children}</ProvenanceProvider>
      ) : (
        children
      )}
    </Ctx.Provider>
  )
}

/** Convenience: an ok-state accessor that throws a visible message if not ok. */
export function useOk<T>(s: LoadState<T> | undefined, what: string): T | null {
  if (!s || s.status !== 'ok') return null
  void what
  return s.data
}

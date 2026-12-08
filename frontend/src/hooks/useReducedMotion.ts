import { useEffect, useState } from 'react'

/**
 * Tracks prefers-reduced-motion and lets the user override it.
 *
 * The brief requires a calm alternative for every animation. Components read
 * `reduced` and choose a non-animated path; the CSS in global.css is the
 * backstop for anything that slips through.
 */
export function useReducedMotion(): { reduced: boolean; system: boolean; setOverride: (v: boolean | null) => void; override: boolean | null } {
  const [system, setSystem] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false,
  )
  const [override, setOverride] = useState<boolean | null>(null)

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const on = () => setSystem(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])

  const reduced = override ?? system
  useEffect(() => {
    document.documentElement.dataset.motion = reduced ? 'reduced' : 'full'
  }, [reduced])

  return { reduced, system, setOverride, override }
}

/** True when the viewport is phone-width. Used to degrade the map and story. */
export function useIsNarrow(breakpoint = 768): boolean {
  const [narrow, setNarrow] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth < breakpoint : false,
  )
  useEffect(() => {
    const on = () => setNarrow(window.innerWidth < breakpoint)
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [breakpoint])
  return narrow
}

/** Detects WebGL availability once, for the fallback path. */
export function useWebGL(): boolean | null {
  const [ok, setOk] = useState<boolean | null>(null)
  useEffect(() => {
    try {
      const c = document.createElement('canvas')
      const gl = c.getContext('webgl2') ?? c.getContext('webgl')
      setOk(Boolean(gl))
    } catch {
      setOk(false)
    }
  }, [])
  return ok
}

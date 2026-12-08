import { useEffect, useRef, useState } from 'react'

/**
 * Counts a number up to its target.
 *
 * The FINAL value is always exactly the target, never an approximation: the
 * animation is only a display transition. Under reduced motion the target is
 * set immediately, so the figure is identical and simply not animated.
 */
export function useCountUp(target: number | null, duration = 900, enabled = true): number | null {
  const [value, setValue] = useState<number | null>(target)
  const raf = useRef<number | null>(null)

  useEffect(() => {
    if (target === null || !Number.isFinite(target)) { setValue(target); return }
    if (!enabled || typeof window === 'undefined' || !window.requestAnimationFrame) {
      setValue(target)
      return
    }
    const from = value ?? 0
    const start = performance.now()
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration)
      const eased = 1 - Math.pow(1 - t, 3)
      setValue(from + (target - from) * eased)
      if (t < 1) raf.current = requestAnimationFrame(step)
      else setValue(target)
    }
    raf.current = requestAnimationFrame(step)
    return () => { if (raf.current) cancelAnimationFrame(raf.current) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target, duration, enabled])

  return value
}
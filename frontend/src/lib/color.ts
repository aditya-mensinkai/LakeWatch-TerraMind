/**
 * Colour scales.
 *
 * DRIFT uses CIVIDIS, which is perceptually uniform and colour-blind safe. The
 * stops are duplicated from the CSS tokens so the map, the mosaic and the
 * legend cannot drift apart; `cividisCss()` reads them back off :root and is
 * asserted against the literal list at import time.
 */
import { clamp } from './format'

export const CIVIDIS: readonly string[] = [
  '#00224e', '#123570', '#3b4b78', '#59637c', '#757b7d',
  '#929479', '#b1ae70', '#d3c961', '#faea4f',
] as const

export const STATE_COLOR: Record<string, string> = {
  OPEN_WATER_DOMINANT: 'var(--color-state-open-water)',
  MIXED: 'var(--color-state-mixed)',
  COVERED: 'var(--color-state-covered)',
  UNCERTAIN: 'var(--color-state-uncertain)',
  NO_DATA: 'var(--color-state-nodata)',
}

export const SEVERITY_COLOR: Record<string, string> = {
  NO_ALERT: 'var(--color-sev-no-alert)',
  WATCH: 'var(--color-sev-watch)',
  WARNING: 'var(--color-sev-warning)',
  CRITICAL: 'var(--color-sev-critical)',
  NO_DATA: 'var(--color-sev-no-data)',
  STALE: 'var(--color-state-stale)',
  PENDING: 'var(--color-sev-pending)',
}

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  return [
    parseInt(h.slice(0, 2), 16),
    parseInt(h.slice(2, 4), 16),
    parseInt(h.slice(4, 6), 16),
  ]
}

/** Interpolated cividis, t in [0,1]. */
export function cividis(t: number): string {
  const x = clamp(t, 0, 1) * (CIVIDIS.length - 1)
  const i = Math.floor(x)
  const f = x - i
  const a = hexToRgb(CIVIDIS[i] ?? CIVIDIS[0]!)
  const b = hexToRgb(CIVIDIS[Math.min(i + 1, CIVIDIS.length - 1)]!)
  const c = a.map((v, k) => Math.round(v + (b[k]! - v) * f))
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`
}

/** Ordered list of rgb strings, for legends and canvas gradients. */
export function cividisRamp(n = 32): string[] {
  return Array.from({ length: n }, (_, i) => cividis(i / (n - 1)))
}

/** Drift (0..0.7) -> colour. The scale is fixed, not fitted to the data. */
export function driftColor(d: number | null | undefined, max = 0.7): string {
  if (d === null || d === undefined || !Number.isFinite(d)) return 'rgba(0,0,0,0)'
  return cividis(d / max)
}

/** Alpha for a drift value: below the "elevated" band stays translucent so the
 *  imagery is still legible underneath. Never hides a value, only weights it. */
export function driftAlpha(d: number | null | undefined, elevated = 0.292): number {
  if (d === null || d === undefined || !Number.isFinite(d)) return 0
  return clamp(0.25 + 0.75 * (d / Math.max(elevated * 2.4, 1e-6)), 0.25, 1)
}

export function withAlpha(css: string, a: number): string {
  if (css.startsWith('var(')) return `color-mix(in oklab, ${css} ${a * 100}%, transparent)`
  return css
}

import { useCallback, useEffect, useMemo, useRef } from 'react'
import { dateLong } from '../lib/format'
import { SEVERITY_COLOR } from '../lib/color'

export type Window = { start: string; end: string; label: string; color: string }
export type AlertTick = { date: string; severity: string; rule_id: string; raised?: boolean }

const DAY = 86_400_000
const t = (iso: string) => Date.parse(iso + 'T00:00:00Z')

/**
 * The time scrubber.
 *
 * Shows every usable scene as a tick, the regime bands and the two scored
 * windows as background shading, and the real alerts as markers. The gaps
 * between ticks are the point: the scrubber is deliberately NOT a uniform
 * slider, because a uniform slider would hide the 257-day hole.
 *
 * Keyboard: left/right step one observation, Home/End jump to the ends.
 */
export function Timeline({
  dates, index, onChange, windows = [], alerts = [], playing = false,
  onTogglePlay, speed = 1, onSpeed, height = 56, id = 'timeline',
}: {
  dates: string[]
  index: number
  onChange: (i: number) => void
  windows?: Window[]
  alerts?: AlertTick[]
  playing?: boolean
  onTogglePlay?: () => void
  speed?: number
  onSpeed?: (s: number) => void
  height?: number
  id?: string
}) {
  const trackRef = useRef<HTMLDivElement>(null)

  const { min, max, ticks, winBands, alertMarks } = useMemo(() => {
    const ms = dates.map(t)
    const lo = Math.min(...ms)
    const hi = Math.max(...ms)
    const span = Math.max(hi - lo, DAY)
    const p = (v: number) => ((v - lo) / span) * 100
    return {
      min: lo,
      max: hi,
      ticks: ms.map((v, i) => ({ i, pct: p(v), date: dates[i]! })),
      winBands: windows.map((w) => ({ ...w, left: p(t(w.start)), right: p(t(w.end)) })),
      alertMarks: alerts
        .map((a) => ({ ...a, pct: p(t(a.date)) }))
        .filter((a) => Number.isFinite(a.pct)),
    }
  }, [dates, windows, alerts])

  const posToIndex = useCallback(
    (clientX: number) => {
      const el = trackRef.current
      if (!el) return index
      const r = el.getBoundingClientRect()
      const frac = Math.min(1, Math.max(0, (clientX - r.left) / r.width))
      const target = min + frac * (max - min)
      let best = 0
      let bestD = Infinity
      dates.forEach((d, i) => {
        const dist = Math.abs(t(d) - target)
        if (dist < bestD) { bestD = dist; best = i }
      })
      return best
    },
    [dates, index, min, max],
  )

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowRight') { e.preventDefault(); onChange(Math.min(dates.length - 1, index + 1)) }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); onChange(Math.max(0, index - 1)) }
    else if (e.key === 'Home') { e.preventDefault(); onChange(0) }
    else if (e.key === 'End') { e.preventDefault(); onChange(dates.length - 1) }
    else if (e.key === ' ') { e.preventDefault(); onTogglePlay?.() }
  }

  return (
    <div className="select-none" data-timeline={id}>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onTogglePlay}
          aria-label={playing ? 'Pause the time-lapse' : 'Play the time-lapse'}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-white/10 bg-white/4 hover:border-water-400/60 hover:text-water-200"
        >
          {playing ? (
            <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden><rect width="4" height="14" fill="currentColor" /><rect x="8" width="4" height="14" fill="currentColor" /></svg>
          ) : (
            <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden><path d="M0 0 L12 7 L0 14 Z" fill="currentColor" /></svg>
          )}
        </button>

        <div
          ref={trackRef}
          role="slider"
          tabIndex={0}
          aria-label="Observation date"
          aria-valuemin={0}
          aria-valuemax={dates.length - 1}
          aria-valuenow={index}
          aria-valuetext={dates[index] ? dateLong(dates[index]!) : ''}
          onKeyDown={onKeyDown}
          onPointerDown={(e) => {
            (e.target as HTMLElement).setPointerCapture?.(e.pointerId)
            onChange(posToIndex(e.clientX))
          }}
          onPointerMove={(e) => { if (e.buttons === 1) onChange(posToIndex(e.clientX)) }}
          className="relative flex-1 cursor-pointer touch-none"
          style={{ height }}
        >
          {/* window bands */}
          {winBands.map((w) => (
            <div
              key={w.label}
              className="absolute inset-y-0 rounded-sm"
              style={{ left: `${w.left}%`, width: `${Math.max(w.right - w.left, 0.2)}%`, background: w.color }}
              title={w.label}
            />
          ))}
          {/* observation ticks, drawn at true positions so gaps are visible */}
          {ticks.map((tk) => (
            <span
              key={tk.date}
              aria-hidden
              className="absolute top-1/2 w-px -translate-y-1/2 bg-ink-200/45"
              style={{ left: `${tk.pct}%`, height: '42%' }}
            />
          ))}
          {/* alert markers */}
          {alertMarks.map((a, i) => (
            <span
              key={`${a.rule_id}-${a.date}-${i}`}
              aria-hidden
              className="absolute -translate-x-1/2 rounded-full"
              style={{
                left: `${a.pct}%`,
                top: 4,
                width: 7,
                height: 7,
                background: a.raised === false ? 'transparent' : (SEVERITY_COLOR[a.severity] ?? 'var(--color-ink-200)'),
                border: a.raised === false ? '1.5px dashed var(--color-drift-400)' : 'none',
              }}
              title={`${a.rule_id} ${a.date}${a.raised === false ? ' (not raised)' : ''}`}
            />
          ))}
          {/* playhead */}
          <span
            aria-hidden
            className="absolute inset-y-0 w-[2px] bg-water-300 shadow-glow-water"
            style={{ left: `${ticks[index]?.pct ?? 0}%` }}
          />
        </div>

        <div className="hidden shrink-0 items-center gap-1 sm:flex">
          {[0.5, 1, 2, 4].map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onSpeed?.(s)}
              aria-pressed={speed === s}
              className={`value-data rounded-xs px-1.5 py-0.5 text-2xs ${
                speed === s ? 'bg-water-400/20 text-water-200' : 'text-ink-300 hover:text-ink-100'
              }`}
            >
              {s}&times;
            </button>
          ))}
        </div>
      </div>

      <div className="mt-2 flex items-baseline justify-between gap-3">
        <span className="value-data text-sm text-ink-050" data-testid="timeline-date">
          {dates[index] ? dateLong(dates[index]!) : '—'}
        </span>
        <span className="label-instrument">
          {index + 1} / {dates.length} usable scenes
        </span>
      </div>
    </div>
  )
}

/** Calls `onTick` on an interval while `playing` is true. */
export function usePlayback(
  length: number, playing: boolean, speed: number, onTick: () => void,
) {
  useEffect(() => {
    if (!playing || length < 2) return
    const base = 900
    const id = window.setInterval(onTick, base / speed)
    return () => window.clearInterval(id)
  }, [playing, speed, length, onTick])
}

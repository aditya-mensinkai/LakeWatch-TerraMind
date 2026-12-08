import { useCallback, useEffect, useMemo, useState } from 'react'
import { useApp } from '../../state/AppState'
import { usePlayback, Timeline } from '../../components/Timeline'
import { OpenWaterCurve } from './OpenWaterCurve'
import { dateLong, humanState, pct } from '../../lib/format'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { Badge } from '../../components/Badge'

/**
 * S0 hero: the time-lapse.
 *
 * Cross-fades real usable scenes from 2017 to 2026 under a date counter, with
 * the core open-water curve drawing underneath. The point a viewer should take
 * away is the 2019-2020 collapse from open water to vegetation-like cover --
 * and that it is visible in the measurements, not asserted.
 *
 * Under reduced motion the cross-fade is replaced by an instant swap: the
 * information is identical, only the transition is removed.
 */
export function TimeLapse() {
  const app = useApp()
  const { dateIndex, setDateIndex, dates, reduced, advance } = app
  const [speed, setSpeed] = useState(1)
  /** the viewer's own choice; null until they touch the transport */
  const [manual, setManual] = useState<boolean | null>(null)
  /** true only while the hero is actually on screen */
  const [heroVisible, setHeroVisible] = useState(false)

  /**
   * Playback is scoped to the hero.
   *
   * This used to start once when the hero was first seen and never stop, which
   * mattered far beyond S0: `advance` drives the app-wide date, and every
   * downstream visual is keyed to it. The date ticked on for the whole visit, so
   * ModelBlock's staged reveal (which restarts on each date) was reset every
   * 900 ms and could never reach its last step -- it advertised "awaiting"
   * forever -- and any scene image asked to load a new date before it had
   * finished the previous one. A hero animation must not keep driving a global
   * clock after the hero has left the screen.
   *
   * The viewer's explicit choice wins: press pause and it stays paused, even on
   * re-entry. Under reduced motion nothing autoplays at all, because a clock the
   * viewer cannot see moving is worse than a still frame.
   */
  const playing = manual ?? (heroVisible && !reduced)

  usePlayback(dates.length, playing, speed, useCallback(() => advance(1), [advance]))

  const date = dates[dateIndex] ?? null
  const prev = dates[Math.max(0, dateIndex - 1)] ?? null

  useEffect(() => {
    if (reduced) return
    const el = document.getElementById('story-hero-visual')
    if (!el || !('IntersectionObserver' in window)) return
    const io = new IntersectionObserver((ents) => {
      for (const e of ents) setHeroVisible(e.isIntersecting)
    }, { threshold: 0.35 })
    io.observe(el)
    return () => {
      io.disconnect()
      setHeroVisible(false)
    }
  }, [reduced])

  const togglePlay = useCallback(() => {
    setManual((p) => !(p ?? (heroVisible && !reduced)))
  }, [heroVisible, reduced])

  const year = date?.slice(0, 4) ?? ''
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
  const row = useMemo(
    () => ts?.series.find((r) => r.date === date) ?? null,
    [ts, date],
  )

  const transition = date && date >= '2019-10-01' && date <= '2020-09-30'

  return (
    <div id="story-hero-visual" className="flex flex-col gap-3">
      <div className="relative mx-auto aspect-square w-full max-w-[min(100%,58vh)] overflow-hidden rounded-lg bg-ink-900 ring-1 ring-inset ring-white/10">
        {/* absent chip cell, drawn behind the image so transparent pixels reveal it */}
        <span
          aria-hidden
          className="absolute right-0 top-0 h-1/2 w-1/2"
          style={{
            backgroundImage:
              'repeating-linear-gradient(45deg, rgba(255,255,255,0.06) 0 1px, transparent 1px 9px)',
          }}
        />
        {/* previous frame, for the cross-fade */}
        {!reduced && prev && prev !== date ? (
          <img
            key={`prev-${prev}`}
            src={`data/imagery/${prev}_true.webp`}
            alt=""
            aria-hidden
            className="absolute inset-0 h-full w-full object-cover"
            loading="eager"
            decoding="async"
          />
        ) : null}
        {date ? (
          <img
            key={`cur-${date}`}
            src={`data/imagery/${date}_true.webp`}
            alt={`Bellandur, ${date}`}
            className={`relative h-full w-full object-cover ${reduced ? '' : 'animate-[fadein_600ms_ease-out]'}`}
            onError={(e) => { (e.currentTarget as HTMLImageElement).style.opacity = '0' }}
          />
        ) : null}

        {/* overlays: scrims top and bottom so the text never sits on raw pixels */}
        <div className="pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b from-ink-950/85 to-transparent" />
        <div className="pointer-events-none absolute inset-0 flex flex-col justify-between p-3 sm:p-4">
          <div className="flex items-start justify-between gap-2">
            <Badge kind="real">Real data</Badge>
            {transition ? (
              <span className="chip badge-illustrative">Regime change</span>
            ) : (
              <span className="chip">{row?.season ?? ''}</span>
            )}
          </div>
          <div className="flex items-end justify-between gap-3">
            <div className="rounded-md bg-ink-950/55 px-2 py-1 backdrop-blur-sm">
              <div className="value-data text-4xl leading-none text-ink-050 sm:text-5xl">
                {year}
              </div>
              <div className="value-data text-xs text-ink-200">{dateLong(date ?? '')}</div>
            </div>
            <div className="rounded-md bg-ink-950/55 px-2 py-1 text-right backdrop-blur-sm">
              <div className="label-instrument text-water-200">open water</div>
              <div className="value-data text-2xl leading-none text-water-200">
                {pct(row?.open_water_frac ?? null, 0)}
              </div>
              <div className="text-2xs text-ink-200">
                {row?.state ? humanState(row.state) : row?.window === 'heldout' ? 'covered / mixed' : ''}
              </div>
            </div>
          </div>
        </div>
        <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 rotate-0 text-[8px] text-ink-400">
          no chip here
        </span>
      </div>

      <OpenWaterCurve height={70} progress={dates.length ? (dateIndex + 1) / dates.length : 1} markDate={date} />

      <div className="flex flex-wrap items-center gap-2">
        <ProvenanceChip metric="imagery" label="imagery" />
        <ProvenanceChip metric="open_water_frac" label="open water" />
        <ProvenanceChip metric="regimes" label="regimes" />
        <span className="text-2xs text-ink-300">
          Contains modified Copernicus Sentinel data 2017&ndash;2026
        </span>
      </div>

      <Timeline
        dates={dates} index={dateIndex} onChange={setDateIndex}
        playing={playing} onTogglePlay={togglePlay}
        speed={speed} onSpeed={setSpeed} height={44} id="hero"
      />
    </div>
  )
}
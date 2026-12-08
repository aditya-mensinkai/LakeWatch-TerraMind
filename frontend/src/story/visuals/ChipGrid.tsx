import { useEffect, useRef, useState } from 'react'
import { useApp } from '../../state/AppState'
import { SceneImage } from '../../components/SceneImage'
import { Badge } from '../../components/Badge'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { CHIP_ORIGIN, ENVELOPE_PX, SCORING_CHIP, TOKENS_PER_SIDE, TOKEN_PX } from '../../lib/grid'

/**
 * S4: the fixed chip grid.
 *
 * The window slides in from off-grid, then SNAPS to a chip boundary. The snap is
 * the idea: the grid is fixed in space, not fitted to the lake, so the same
 * pixels are comparable across nine years. Then the 14x14 token grid draws in.
 *
 * A hovered token is 160 m on a side (16 px at 10 m), which is stated on the
 * tile itself rather than left to the viewer's arithmetic.
 *
 * The animation is gated on visibility, not on mount. `LazyMount` mounts the
 * visual a screen early, so a mount-driven sequence ran its full 1.9 s while
 * still off-screen: a reader who scrolled to S4 met the snapped end state and
 * never saw the snap. Starting the phases when the drawing is actually on screen
 * is the difference between an animation and a static picture.
 */
export function ChipGrid() {
  const app = useApp()
  const reduced = app.reduced
  const date = app.date ?? ''
  const hostRef = useRef<HTMLDivElement | null>(null)
  const [visible, setVisible] = useState(false)
  const [phase, setPhase] = useState(reduced ? 3 : 0)
  const [hover, setHover] = useState<{ r: number; c: number } | null>(null)

  /* true only while the drawing is on screen, so the sequence plays when watched */
  useEffect(() => {
    if (reduced) return
    const el = hostRef.current
    if (!el || !('IntersectionObserver' in window)) { setVisible(true); return }
    const io = new IntersectionObserver((ents) => {
      for (const e of ents) setVisible(e.isIntersecting)
    }, { threshold: 0.35 })
    io.observe(el)
    return () => io.disconnect()
  }, [reduced])

  useEffect(() => {
    if (reduced) { setPhase(3); return }
    if (!visible) { setPhase(0); return }
    setPhase(0)
    const t1 = window.setTimeout(() => setPhase(1), 200)
    const t2 = window.setTimeout(() => setPhase(2), 1300)
    const t3 = window.setTimeout(() => setPhase(3), 1900)
    return () => { window.clearTimeout(t1); window.clearTimeout(t2); window.clearTimeout(t3) }
  }, [reduced, visible])

  const origin = CHIP_ORIGIN[SCORING_CHIP]!
  const px = (v: number) => `${(v / ENVELOPE_PX) * 100}%`

  return (
    <div className="flex flex-col gap-3">
      <div ref={hostRef} className="relative overflow-hidden rounded-lg ring-1 ring-inset ring-white/10">
        <SceneImage date={date} kind="true" showAttribution={false} markAbsentCell className="aspect-square" />

        {/* the sliding window */}
        <div
          className="pointer-events-none absolute border-2 border-water-300 bg-water-300/5"
          style={{
            left: phase === 0 ? '62%' : px(origin.x),
            top: phase === 0 ? '6%' : px(origin.y),
            width: px(224),
            height: px(224),
            opacity: phase === 0 ? 0.6 : 1,
            transition: reduced ? 'none' : 'left 900ms cubic-bezier(0.16,1,0.3,1), top 900ms cubic-bezier(0.16,1,0.3,1), opacity 300ms',
            boxShadow: phase >= 2 ? '0 0 0 1px rgba(53,214,234,0.4), 0 0 40px -10px rgba(53,214,234,0.5)' : 'none',
          }}
        >
          {phase >= 2 ? (
            <span className="absolute -top-5 left-0 value-data text-2xs text-water-200">
              chip {SCORING_CHIP} &middot; snapped
            </span>
          ) : null}

          {/* token grid, staggered in */}
          {phase >= 2 ? (
            <svg viewBox="0 0 224 224" className="absolute inset-0 h-full w-full" aria-hidden>
              {Array.from({ length: TOKENS_PER_SIDE + 1 }, (_, k) => (
                <g key={k}>
                  <line x1={k * TOKEN_PX} y1={0} x2={k * TOKEN_PX} y2={224}
                    stroke="rgba(255,255,255,0.35)" strokeWidth={0.5}
                    style={{ opacity: phase >= 3 ? 1 : 0, transition: reduced ? 'none' : `opacity 260ms ${k * 28}ms` }} />
                  <line x1={0} y1={k * TOKEN_PX} x2={224} y2={k * TOKEN_PX}
                    stroke="rgba(255,255,255,0.35)" strokeWidth={0.5}
                    style={{ opacity: phase >= 3 ? 1 : 0, transition: reduced ? 'none' : `opacity 260ms ${k * 28}ms` }} />
                </g>
              ))}
            </svg>
          ) : null}

          {/* hover canvas over the tokens */}
          {phase >= 3 ? (
            <div className="pointer-events-auto absolute inset-0 grid"
              style={{ gridTemplateColumns: `repeat(${TOKENS_PER_SIDE}, 1fr)` }}
              onMouseLeave={() => setHover(null)}
            >
              {Array.from({ length: TOKENS_PER_SIDE * TOKENS_PER_SIDE }, (_, i) => {
                const r = Math.floor(i / TOKENS_PER_SIDE)
                const c = i % TOKENS_PER_SIDE
                return (
                  <span
                    key={i}
                    onMouseEnter={() => setHover({ r, c })}
                    className={`${hover && hover.r === r && hover.c === c ? 'bg-white/25 ring-1 ring-white/70' : ''}`}
                    title={`token r${r} c${c} · 160 m`}
                  />
                )
              })}
            </div>
          ) : null}
        </div>

        <div className="absolute right-2 top-2 flex flex-col items-end gap-1">
          <Badge kind="real">Real grid</Badge>
          <span className="chip">224 px &middot; 2.24 km</span>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2">
        <div className="panel p-2.5">
          <div className="label-instrument">chip</div>
          <div className="value-data mt-0.5 text-sm text-ink-050">224 &times; 224 px</div>
          <div className="text-2xs text-ink-300">2,240 m at 10 m</div>
        </div>
        <div className="panel p-2.5">
          <div className="label-instrument">token</div>
          <div className="value-data mt-0.5 text-sm text-ink-050">16 &times; 16 px</div>
          <div className="text-2xs text-ink-300">160 m &middot; 14 &times; 14 = 196</div>
        </div>
        <div className="panel p-2.5">
          <div className="label-instrument">hover</div>
          <div className="value-data mt-0.5 text-sm text-water-200">
            {hover ? `r${hover.r} c${hover.c}` : '—'}
          </div>
          <div className="text-2xs text-ink-300">{hover ? '160 m footprint' : 'hover a token'}</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <ProvenanceChip metric="scoring_set" label="grid" />
        <ProvenanceChip metric="imagery" label="pixels" />
        <span className="text-2xs text-ink-300">
          The grid is fixed in space, not fitted to the lake, so the same 160 m cells are
          comparable across all years.
        </span>
      </div>
    </div>
  )
}
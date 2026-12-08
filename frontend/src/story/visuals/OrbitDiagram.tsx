import { useApp } from '../../state/AppState'
import { Badge } from '../../components/Badge'

/**
 * S1: a SCHEMATIC of the Sentinel-2 orbit and swath.
 *
 * Everything in this component is schematic -- the orbit, the satellite, the
 * swath cone. It is labelled as such and is deliberately NOT used to carry any
 * measured value. The numbers that appear alongside it are real and are drawn
 * from scenes.json.
 *
 * Geometry being illustrated: sun-synchronous, near-polar, ~786 km, a 290 km
 * swath and a 5-day revisit for the two-satellite constellation. Those are
 * published mission parameters, not measurements from this project, so they are
 * labelled ASSUMED (mission reference) rather than VERIFIED.
 *
 * The satellite travels the orbit ellipse. It used to be animated with a bare
 * `rotate()` about the diagram's centre, which does not move a point along an
 * ellipse: a rotation about the centre traces a CIRCLE whose radius is the
 * satellite's own distance from that centre -- here about 24 units. The body
 * therefore jittered in a small ring near the middle of the panel, nowhere near
 * the drawn orbit, while its swath cone stayed behind at a fixed place. The
 * satellite is now translated along points sampled from the same ellipse that is
 * drawn, and the cone and nadir line ride with it, so the instrument always
 * keeps the footprint it is meant to be imaging.
 */

/** The drawn orbit. The satellite positions below are sampled from these. */
const ORBIT = { cx: 200, cy: 112, rx: 142, ry: 52 }
/** Frames sampled around the orbit; enough that the ellipse reads as smooth. */
const FRAMES = 24
const DURATION_S = 18
/** Half-width and length of the swath cone, in user units, pointing downward. */
const SWATH_HALF = 48
const SWATH_LEN = 76

function at(deg: number) {
  const r = (deg * Math.PI) / 180
  return {
    x: ORBIT.cx + ORBIT.rx * Math.cos(r),
    y: ORBIT.cy + ORBIT.ry * Math.sin(r),
  }
}

/** The bottom of the orbit: directly over the lake, cone pointing at it. */
const STILL = at(90)

/** `transform: translate(...)` stops, sampled once at module load. */
const KEYFRAMES = Array.from({ length: FRAMES + 1 }, (_, i) => {
  const p = at((360 * i) / FRAMES)
  return `${((i / FRAMES) * 100).toFixed(3)}% { transform: translate(${p.x.toFixed(2)}px, ${p.y.toFixed(2)}px); }`
}).join('\n          ')

export function OrbitDiagram({ className = '' }: { className?: string }) {
  const app = useApp()
  const reduced = app.reduced

  return (
    <div className={`relative overflow-hidden rounded-lg border border-white/10 bg-ink-900 ${className}`}>
      <svg viewBox="0 0 400 250" className="block w-full" role="img" aria-label="Schematic of the Sentinel-2 orbit and imaging swath">
        <defs>
          {/* A vertical ramp, not a radial one: only a band near the top of the
              earth circle is ever on screen, so the glow has to be placed where
              that band is. */}
          <linearGradient id="earth" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#17a2b8" stopOpacity="0.5" />
            <stop offset="12%" stopColor="#0d6b7d" stopOpacity="0.75" />
            <stop offset="34%" stopColor="#053039" />
            <stop offset="100%" stopColor="#04070a" />
          </linearGradient>
          <linearGradient id="swath" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#35d6ea" stopOpacity="0" />
            <stop offset="50%" stopColor="#35d6ea" stopOpacity="0.4" />
            <stop offset="100%" stopColor="#35d6ea" stopOpacity="0" />
          </linearGradient>
        </defs>

        {/* earth limb: a large circle whose top arc crosses the panel */}
        <circle cx="200" cy="470" r="280" fill="url(#earth)" stroke="#1a7690" strokeWidth="1" />
        {/* graticule */}
        <g stroke="#35d6ea" strokeOpacity="0.13" strokeWidth="0.7" fill="none">
          <ellipse cx="200" cy="470" rx="170" ry="26" />
          <ellipse cx="200" cy="470" rx="120" ry="13" />
          <ellipse cx="200" cy="470" rx="64" ry="5" />
        </g>

        {/* orbit path -- the same ellipse the satellite is placed along */}
        <ellipse
          cx={ORBIT.cx} cy={ORBIT.cy} rx={ORBIT.rx} ry={ORBIT.ry}
          fill="none" stroke="#8ea3b1" strokeOpacity="0.55" strokeWidth="1" strokeDasharray="4 4"
        />

        {/* the lake, on the surface below the orbit */}
        <g>
          <circle cx="200" cy="212" r="4.5" fill="#35d6ea" />
          <circle cx="200" cy="212" r="9" fill="none" stroke="#35d6ea" strokeOpacity="0.45" />
          <text x="213" y="216" fill="#cfe9ef" fontSize="9" fontFamily="var(--font-mono)">Bellandur</text>
        </g>

        {/* the satellite and its instrument.
            Placed at the bottom of the orbit when motion is reduced -- that is
            the one frame where the swath is over the lake, which is the whole
            point of the picture. While animating, the keyframes set the
            transform, so no inline transform is applied. */}
        <g
          className={reduced ? '' : 'orbit-sat'}
          style={reduced ? { transform: `translate(${STILL.x}px, ${STILL.y}px)` } : undefined}
        >
          {/* swath cone + nadir line: drawn downward in local coordinates, so it
              travels with the satellite and always points at the surface */}
          <path d={`M0 8 L${-SWATH_HALF} ${SWATH_LEN} L${SWATH_HALF} ${SWATH_LEN} Z`} fill="url(#swath)" />
          <path
            d={`M0 8 L${-SWATH_HALF} ${SWATH_LEN} Q0 ${SWATH_LEN + 16} ${SWATH_HALF} ${SWATH_LEN} Z`}
            fill="#35d6ea" fillOpacity="0.12"
          />
          <line
            x1={-SWATH_HALF} y1={SWATH_LEN} x2={SWATH_HALF} y2={SWATH_LEN}
            stroke="#35d6ea" strokeOpacity="0.35" strokeDasharray="3 3"
          />
          <line x1="0" y1="8" x2="0" y2={SWATH_LEN} stroke="#c2d0d9" strokeOpacity="0.4" strokeDasharray="2 2" />
          {/* body, centred on the group origin */}
          <rect x="-11" y="-5" width="22" height="10" rx="1.5" fill="#c2d0d9" />
          <rect x="-21" y="-3" width="9" height="6" fill="#35d6ea" />
          <rect x="12" y="-3" width="9" height="6" fill="#35d6ea" />
          <circle cx="0" cy="0" r="2" fill="#04070a" />
        </g>

        {/* top-left: the bottom of the panel is the lit surface, where this
            would be illegible */}
        <text x="12" y="14" fill="#5d7484" fontSize="8" fontFamily="var(--font-mono)">
          not to scale
        </text>
      </svg>

      {/* motion, disabled under reduced motion */}
      {!reduced ? (
        <style>{`
          .orbit-sat { animation: orbitsat ${DURATION_S}s linear infinite; }
          @keyframes orbitsat {
          ${KEYFRAMES}
          }
          @media (prefers-reduced-motion: reduce) { .orbit-sat { animation: none; } }
        `}</style>
      ) : null}

      <div className="absolute right-2 top-2 flex flex-col items-end gap-1">
        <Badge kind="schematic">Schematic</Badge>
      </div>

      {/* Mission parameters live OUTSIDE the SVG, in normal flow.
          Inside the viewBox this line was 54 monospace characters wide and ran
          the full width of the drawing, straight under the SCHEMATIC badge and
          the geometry chip -- the words were literally on top of each other.
          As a wrapping row it cannot collide at any width. */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-white/8 px-3 py-2">
        <span className="value-data text-2xs text-ink-200">
          sun-synchronous &middot; ~786 km &middot; 290 km swath &middot; 5-day revisit
        </span>
        <span className="chip" title="mission parameters are published reference values, not measurements from this project">
          orbit geometry: assumed
        </span>
      </div>
    </div>
  )
}

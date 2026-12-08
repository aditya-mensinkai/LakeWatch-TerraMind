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
 */
export function OrbitDiagram({ className = '' }: { className?: string }) {
  const app = useApp()
  const reduced = app.reduced

  return (
    <div className={`relative overflow-hidden rounded-lg border border-white/10 bg-ink-900 ${className}`}>
      <svg viewBox="0 0 400 260" className="block w-full" role="img" aria-label="Schematic of the Sentinel-2 orbit and imaging swath">
        <defs>
          <radialGradient id="earth" cx="50%" cy="120%" r="90%">
            <stop offset="0%" stopColor="#0f8a9c" stopOpacity="0.45" />
            <stop offset="60%" stopColor="#06333d" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#04070a" />
          </radialGradient>
          <linearGradient id="swath" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#35d6ea" stopOpacity="0" />
            <stop offset="50%" stopColor="#35d6ea" stopOpacity="0.35" />
            <stop offset="100%" stopColor="#35d6ea" stopOpacity="0" />
          </linearGradient>
        </defs>

        {/* earth limb */}
        <circle cx="200" cy="300" r="170" fill="url(#earth)" stroke="#12556b" strokeWidth="1" />
        {/* graticule */}
        <g stroke="#35d6ea" strokeOpacity="0.12" strokeWidth="0.7" fill="none">
          <ellipse cx="200" cy="300" rx="170" ry="52" />
          <ellipse cx="200" cy="300" rx="145" ry="40" />
          <ellipse cx="200" cy="300" rx="110" ry="26" />
        </g>

        {/* orbit path */}
        <ellipse
          cx="200" cy="120" rx="150" ry="66"
          fill="none" stroke="#8ea3b1" strokeOpacity="0.55" strokeWidth="1" strokeDasharray="4 4"
        />

        {/* swath cone */}
        <path d="M170 120 L20 232 L120 236 Z" fill="url(#swath)" />
        <path d="M170 120 L120 236 A170 170 0 0 1 60 232 Z" fill="#35d6ea" fillOpacity="0.14" />
        <line x1="170" y1="120" x2="60" y2="232" stroke="#35d6ea" strokeOpacity="0.35" strokeDasharray="3 3" />

        {/* satellite */}
        <g className={reduced ? '' : 'orbit-sat'}>
          <rect x="160" y="114" width="22" height="10" rx="1.5" fill="#c2d0d9" />
          <rect x="150" y="116" width="9" height="6" fill="#35d6ea" />
          <rect x="183" y="116" width="9" height="6" fill="#35d6ea" />
          <circle cx="171" cy="119" r="2" fill="#04070a" />
        </g>

        {/* nadir line */}
        <line x1="171" y1="124" x2="171" y2="150" stroke="#c2d0d9" strokeOpacity="0.4" strokeDasharray="2 2" />

        {/* the lake, on the limb */}
        <g>
          <circle cx="150" cy="214" r="4.5" fill="#35d6ea" />
          <circle cx="150" cy="214" r="9" fill="none" stroke="#35d6ea" strokeOpacity="0.45" />
          <text x="163" y="218" fill="#cfe9ef" fontSize="9" fontFamily="var(--font-mono)">Bellandur</text>
        </g>

        <text x="14" y="22" fill="#8ea3b1" fontSize="9" fontFamily="var(--font-mono)" letterSpacing="1.5">
          SUN-SYNCHRONOUS &middot; ~786 km &middot; 290 km SWATH &middot; 5-DAY REVISIT
        </text>
        <text x="14" y="250" fill="#5d7484" fontSize="8" fontFamily="var(--font-mono)">
          not to scale
        </text>
      </svg>

      {/* motion, disabled under reduced motion */}
      {!reduced ? (
        <style>{`
          .orbit-sat { animation: orbitsat 18s linear infinite; transform-origin: 200px 120px; }
          @keyframes orbitsat { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
          @media (prefers-reduced-motion: reduce) { .orbit-sat { animation: none; } }
        `}</style>
      ) : null}

      <div className="absolute right-2 top-2 flex flex-col items-end gap-1">
        <Badge kind="schematic">Schematic</Badge>
        <span className="chip" title="mission parameters are published reference values, not measurements from this project">
          orbit geometry: assumed
        </span>
      </div>
    </div>
  )
}
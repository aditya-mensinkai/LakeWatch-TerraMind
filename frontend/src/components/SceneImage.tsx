import { useEffect, useState } from 'react'
import { useApp } from '../state/AppState'

export type SceneKind = 'true' | 'false' | 'mask'

/**
 * A Sentinel-2 envelope mosaic.
 *
 * Rule 3: every image shown is Sentinel-2, and every image carries the
 * Copernicus attribution with its year. The attribution here is rendered from
 * the date, not hard-coded, so it cannot silently become wrong.
 *
 * If the browser cannot read `data/imagery/` (the file:// case), this renders an
 * explicit "data not reachable" panel rather than a broken image.
 */
export function SceneImage({
  date, kind = 'true', alt, className = '', showAttribution = true, sizes,
  thumb = false, markAbsentCell = false,
}: {
  date: string
  kind?: SceneKind
  alt?: string
  className?: string
  showAttribution?: boolean
  sizes?: string
  /** use the pre-generated thumbnail (for small tiles) */
  thumb?: boolean
  /** draw a hatch in the chip quadrant that has no chip; only exact on square images */
  markAbsentCell?: boolean
}) {
  const app = useApp()
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    setFailed(false)
    setLoaded(false)
  }, [date, kind])

  const year = date.slice(0, 4)
  const src = thumb && kind === 'true'
    ? `data/imagery/thumbs/${date}_true.webp`
    : `data/imagery/${date}_${kind}.webp`
  const label = alt ?? `${kind === 'true' ? 'True' : kind === 'false' ? 'False' : 'Index'} colour, ${date}`

  if (failed || app.imageryReachable === false) {
    return (
      <div
        className={`flex flex-col items-center justify-center gap-2 rounded-md border border-dashed border-drift-400/40 bg-drift-400/5 p-6 text-center ${className}`}
        data-imagery-unavailable={date}
      >
        <span className="label-instrument text-drift-300">Imagery not reachable</span>
        <p className="max-w-sm text-xs leading-relaxed text-ink-200">
          The exported images sit in <code className="value-data">data/imagery/</code>. A browser
          cannot read them when the page is opened straight from a file. Serve the folder over
          http, or use the single-file build, which carries the numbers but not the images.
        </p>
        <p className="value-data text-2xs text-ink-300">{date}</p>
      </div>
    )
  }

  return (
    <figure className={`relative overflow-hidden rounded-md bg-ink-900 ${className}`}>
      {markAbsentCell ? (
        <span
          aria-hidden
          className="absolute right-0 top-0 h-1/2 w-1/2"
          style={{
            backgroundImage:
              'repeating-linear-gradient(45deg, rgba(255,255,255,0.05) 0 1px, transparent 1px 8px)',
          }}
        />
      ) : null}
      <img
        src={src}
        alt={label}
        sizes={sizes}
        loading="lazy"
        decoding="async"
        onLoad={() => setLoaded(true)}
        onError={() => setFailed(true)}
        className={`block h-full w-full object-cover transition-opacity duration-500 ${
          loaded ? 'opacity-100' : 'opacity-0'
        }`}
      />
      {!loaded ? (
        <span className="absolute inset-0 flex items-center justify-center">
          <span className="label-instrument">loading {date}&hellip;</span>
        </span>
      ) : null}
      {showAttribution && loaded ? (
        <figcaption className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-ink-950/85 to-transparent px-2 pb-1 pt-4">
          <span className="text-2xs text-ink-200">
            Contains modified Copernicus Sentinel data {year}
          </span>
        </figcaption>
      ) : null}
    </figure>
  )
}

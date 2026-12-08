import { useCallback, useEffect, useRef, useState } from 'react'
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
  const imgRef = useRef<HTMLImageElement | null>(null)

  /**
   * Reconcile against the element, not only against the load event.
   *
   * When the browser already has the file -- it is in the HTTP cache, or the
   * same date is rendered elsewhere on the page -- the image can be complete
   * before React attaches `onLoad`, and then no event ever arrives. The figure
   * sat on "loading" forever with the picture decoded and invisible underneath
   * it. Reading `complete`/`naturalWidth` off the element after commit closes
   * that window; it is idempotent, so calling it again costs nothing.
   */
  const reconcile = useCallback(() => {
    const el = imgRef.current
    if (el?.complete && el.naturalWidth > 0) setLoaded(true)
  }, [])

  useEffect(() => {
    setFailed(false)
    setLoaded(false)
    reconcile()
  }, [date, kind, reconcile])

  const year = date.slice(0, 4)
  const src = thumb && kind === 'true'
    ? `data/imagery/thumbs/${date}_true.webp`
    : `data/imagery/${date}_${kind}.webp`
  const label = alt ?? `${kind === 'true' ? 'True' : kind === 'false' ? 'False' : 'Index'} colour, ${date}`

  /* "the browser cannot read data/ at all" and "this one file is not here" are
     different failures and get different messages. Reporting a single missing
     file as "imagery not reachable" would be a claim about the whole build. */
  if (app.imageryReachable === false) {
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

  if (failed) {
    return (
      <div
        className={`flex flex-col items-center justify-center gap-2 rounded-md border border-dashed border-ink-300/40 bg-ink-900 p-4 text-center ${className}`}
        data-imagery-unavailable={date}
      >
        <span className="label-instrument text-ink-300">no image for this date</span>
        <p className="max-w-xs text-2xs leading-relaxed text-ink-400">
          <code className="value-data">{src}</code> was requested and did not load. The export
          lists {date} as an imaging date, so either the file is missing from this build or it
          could not be read. The numbers on this page do not depend on it.
        </p>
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
        ref={imgRef}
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

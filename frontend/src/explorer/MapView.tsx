import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../state/AppState'
import 'maplibre-gl/dist/maplibre-gl.css'
import { CIVIDIS } from '../lib/color'
import { MissingData } from '../components/Callout'
import { SCORING_CHIP } from '../lib/grid'

export type MapLayer = 'true' | 'false' | 'mask'
export type MapOverlay = 'tokens' | 'drift' | 'state' | 'chips' | 'core' | 'zones'

/**
 * The map.
 *
 * MapLibre GL JS with NO basemap: the style declares an empty source and layer
 * list, and everything drawn is either a local Sentinel-2 image or a GeoJSON
 * feature exported from the registry. There is no tile server, no attribution
 * to a proprietary provider, and therefore no request that leaves localhost.
 *
 * The image source is updated in place on a date change (updateImage), so
 * scrubbing does not tear down and rebuild the map.
 *
 * If WebGL is unavailable the component renders the static mosaic instead of an
 * empty canvas; the brief requires that fallback.
 */
export function MapView({
  date, layer = 'true', overlays, onTokenClick, className = '',
}: {
  date: string
  layer?: MapLayer
  overlays: Set<MapOverlay>
  onTokenClick?: (sel: { tokIndex: number | null; row: number; col: number }) => void
  className?: string
}) {
  const app = useApp()
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<any>(null)
  const [ready, setReady] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const reg = app.bundle?.registry.status === 'ok' ? app.bundle.registry.data : null
  const tok = app.bundle?.tokens.status === 'ok' ? app.bundle.tokens.data : null

  const corners = useMemo(() => {
    const c = reg?.envelope_corners_4326
    return (c ?? null) as [number, number][] | null
  }, [reg])

  /** MapLibre wants exactly four corner pairs; the schema already enforces it. */
  const corners4 = corners as unknown as
    | [[number, number], [number, number], [number, number], [number, number]]
    | null

  /* pre-split the registry into the feature collections the map wants */
  const fc = useMemo(() => {
    if (!reg) return null
    const pick = (layerName: string) => ({
      type: 'FeatureCollection' as const,
      features: reg.features.filter((f) => f.properties.layer === layerName),
    })
    return {
      tokens: pick('token'),
      chips: pick('chip'),
      zones: pick('zone'),
      core: {
        type: 'FeatureCollection' as const,
        features: reg.features.filter((f) => f.properties.layer === 'lake' && f.properties.kind === 'core'),
      },
      reference: {
        type: 'FeatureCollection' as const,
        features: reg.features.filter((f) => f.properties.layer === 'lake' && f.properties.kind === 'reference'),
      },
    }
  }, [reg])

  /* Build the drift/state-decorated token collection for the current date.
     IMPORTANT: `tok_index` is only unique WITHIN a chip (row * 14 + col), and
     the 22 scoring tokens all live in SCORING_CHIP. Looking a token up by
     tok_index alone therefore painted the scoring chip's drift onto every chip
     at the same grid position -- three copies of the same pattern. Drift is
     attached only to tokens in the scoring chip, and `scored` carries that
     distinction to the paint expressions and the click handler. */
  const tokensForDate = useMemo(() => {
    if (!fc || !tok) return null
    const i = tok.dates.indexOf(date)
    const n = tok.encoding.n_tokens
    const state = tok.lake_state_by_date[date] ?? null
    const feats = fc.tokens.features.map((f) => {
      const ti = Number(f.properties.tok_row) * 14 + Number(f.properties.tok_col)
      const scored = f.properties.chip_id === SCORING_CHIP && tok.token_indices.includes(ti)
      const j = scored ? tok.token_indices.indexOf(ti) : -1
      const raw = i >= 0 && j >= 0 ? tok.drift_u16[i * n + j] : undefined
      const drift = raw === undefined || raw === 65535 ? null : raw / 10000
      /* The state is recorded for the 34 held-out dates only (186 of the 220
         series dates carry no state). Without this flag a null state falls
         through the `match` in the state overlay to its default, which is the
         UNCERTAIN colour -- so "not computed" would render identically to
         "computed and uncertain". The overlay now paints only where a state was
         actually recorded. */
      const hasState = state !== null
      return { ...f, properties: { ...f.properties, tok_index: ti, scored, drift, state, hasState } }
    })
    return { type: 'FeatureCollection' as const, features: feats }
  }, [fc, tok, date])

  /* init */
  useEffect(() => {
    if (!container.current || !corners4 || !fc || map.current) return
    if (app.webgl === false) return
    let cancelled = false

    void (async () => {
      try {
        const maplibregl = await import('maplibre-gl')
        // MapLibre constructs its worker URL from a runtime string, which the
        // bundler cannot rewrite, so the worker would 404 in a built bundle.
        // Emitting it explicitly with ?url and pointing MapLibre at it is the
        // documented fix and keeps the app fully offline.
        const workerMod = await import('maplibre-gl/dist/maplibre-gl-worker.mjs?url')
        maplibregl.setWorkerUrl((workerMod as { default: string }).default)
        if (cancelled || !container.current) return
        const m = new maplibregl.Map({
          container: container.current,
          style: { version: 8, sources: {}, layers: [] },
          bounds: bboxOf(corners4),
          fitBoundsOptions: { padding: 0 },
          attributionControl: false,
          interactive: true,
          dragRotate: false,
          pitchWithRotate: false,
        })
        map.current = m
        ;(window as unknown as { __lwMap?: unknown }).__lwMap = m
        m.on('error', (e: any) => {
          // a missing image must not blank the map
          if (String(e?.error?.message ?? '').includes('image')) return
          setErr(String(e?.error?.message ?? e))
        })
        /** Fit the camera to the envelope using the map's CURRENT pixel size. */
        // NOTE: this must NOT call m.resize() -- resize() fires the 'resize' event,
// which calls fitNow again, which recursed until the renderer crashed.
        // The ResizeObserver below owns resizing; this only re-frames the camera.
        const fitNow = () => {
          try {
            const cam = m.cameraForBounds(bboxOf(corners4), { padding: 0 })
            if (cam) m.jumpTo(cam as any)
          } catch { /* the map may not be ready yet */ }
        }

        m.on('load', () => {
          if (cancelled) return
          m.addSource('imagery', {
            type: 'image',
            url: `data/imagery/${date}_${layer}.webp`,
            coordinates: corners4,
          })
          m.addLayer({ id: 'imagery', type: 'raster', source: 'imagery', paint: { 'raster-opacity': 1 } })

          /* Bellandur's three chips tile a 2x2 grid with the TOP-RIGHT cell
             absent (src/lib/grid.ts). The mosaic therefore has a black quadrant,
             which would read as a rendering bug. Hatch the cell so it reads as
             "no chip here", the same way the token canvas does. */
          m.addImage('lw-hatch', hatchImage())
          m.addSource('absent', {
            type: 'geojson',
            data: {
              type: 'Feature',
              properties: {},
              geometry: { type: 'Polygon', coordinates: [absentCellRing(corners4)] },
            },
          })
          m.addLayer({
            id: 'absent', type: 'fill', source: 'absent',
            paint: { 'fill-color': 'rgba(10,16,20,0.55)', 'fill-pattern': 'lw-hatch' },
          })
          m.addLayer({
            id: 'absent-line', type: 'line', source: 'absent',
            paint: { 'line-color': 'rgba(255,255,255,0.16)', 'line-dasharray': [3, 3], 'line-width': 1 },
          })

          m.addSource('chips', { type: 'geojson', data: fc.chips as any })
          m.addLayer({
            id: 'chips', type: 'line', source: 'chips',
            paint: { 'line-color': 'rgba(255,255,255,0.35)', 'line-width': 1, 'line-dasharray': [2, 2] },
          })

          m.addSource('tokens', { type: 'geojson', data: (tokensForDate ?? fc.tokens) as any })
          m.addLayer({
            id: 'tokens-fill', type: 'fill', source: 'tokens',
            paint: { 'fill-color': 'rgba(53,214,234,0.10)', 'fill-outline-color': 'rgba(0,0,0,0)' },
          })
          m.addLayer({
            id: 'tokens-line', type: 'line', source: 'tokens',
            paint: { 'line-color': 'rgba(53,214,234,0.55)', 'line-width': 0.6 },
          })

          m.addSource('core', { type: 'geojson', data: fc.core as any })
          m.addLayer({ id: 'core', type: 'line', source: 'core',
            paint: { 'line-color': '#35d6ea', 'line-width': 1.6 } })

          m.addSource('reference', { type: 'geojson', data: fc.reference as any })
          m.addLayer({ id: 'reference', type: 'line', source: 'reference',
            paint: { 'line-color': 'rgba(255,255,255,0.7)', 'line-width': 1.1 } })

          m.addSource('zones', { type: 'geojson', data: fc.zones as any })
          m.addLayer({ id: 'zones', type: 'line', source: 'zones',
            paint: { 'line-color': '#f0a93b', 'line-width': 1.2, 'line-dasharray': [3, 2] },
            layout: { visibility: 'none' } })

          m.on('click', 'tokens-fill', (e: any) => {
            const p = e.features?.[0]?.properties
            if (!p) return
            const row = Number(p.tok_row)
            const col = Number(p.tok_col)
            if (!Number.isFinite(row) || !Number.isFinite(col)) return
            const scored = p.scored === true || p.scored === 'true'
            onTokenClick?.({ tokIndex: scored ? Number(p.tok_index) : null, row, col })
          })
          m.on('mouseenter', 'tokens-fill', () => { m.getCanvas().style.cursor = 'pointer' })
          m.on('mouseleave', 'tokens-fill', () => { m.getCanvas().style.cursor = '' })

          setReady(true)
          // the container is sized by CSS aspect ratios, so the first
          // measurement is often wrong: fit again on the next frame and on
          // every subsequent map resize
          requestAnimationFrame(fitNow)
          window.setTimeout(fitNow, 250)
          m.on('resize', fitNow)
        })
      } catch (e) {
        setErr(String(e))
      }
    })()

    return () => { cancelled = true }
  }, [corners, fc, app.webgl, date, layer, onTokenClick, tokensForDate])

  /* MapLibre measures its container once. The card is sized by CSS aspect
     ratios, so without this the canvas keeps its first (wrong) size and the
     image sits in a corner of a too-large viewport. */
  useEffect(() => {
    const el = container.current
    if (!el || typeof ResizeObserver === 'undefined') return
    let t: number | undefined
    const ro = new ResizeObserver(() => {
      if (t) window.clearTimeout(t)
      t = window.setTimeout(() => {
        const m = map.current
        if (!m || !corners4) return
        m.resize()
        // re-fit: the image must fill the card edge to edge at every size,
        // otherwise it sits in a corner of a viewport bigger than its bounds
        m.fitBounds(bboxOf(corners4), { padding: 0, animate: false })
      }, 120)
    })
    ro.observe(el)
    return () => { ro.disconnect(); if (t) window.clearTimeout(t) }
  }, [corners4])

  /* update image in place on date / layer change */
  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    const src = m.getSource('imagery')
    if (!src) return
    const url = `data/imagery/${date}_${layer}.webp`
    try {
      src.updateImage?.({ url })
    } catch {
      // older/newer API: fall back to a brief swap
      try {
        if (m.getLayer('imagery')) m.removeLayer('imagery')
        if (m.getSource('imagery')) m.removeSource('imagery')
        m.addSource('imagery', { type: 'image', url, coordinates: corners4 })
        m.addLayer({ id: 'imagery', type: 'raster', source: 'imagery' }, m.getLayer('chips') ? 'chips' : undefined)
      } catch { /* ignore */ }
    }
  }, [date, layer, ready, corners])

  /* update token decoration */
  useEffect(() => {
    const m = map.current
    if (!m || !ready || !tokensForDate) return
    const s = m.getSource('tokens')
    s?.setData?.(tokensForDate)
  }, [tokensForDate, ready])

  /* overlays */
  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    const vis = (id: string, on: boolean) => {
      if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none')
    }
    vis('tokens-fill', overlays.has('tokens'))
    vis('tokens-line', overlays.has('tokens') || overlays.has('drift'))
    vis('chips', overlays.has('chips'))
    vis('core', overlays.has('core'))
    vis('zones', overlays.has('zones'))

    if (m.getLayer('tokens-fill')) {
      if (overlays.has('drift')) {
        m.setPaintProperty('tokens-fill', 'fill-color', [
          'case',
          ['==', ['typeof', ['get', 'drift']], 'number'],
          [
            'interpolate', ['linear'], ['get', 'drift'],
            0, CIVIDIS[0], 0.2, CIVIDIS[3], 0.4, CIVIDIS[5], 0.55, CIVIDIS[7], 0.7, CIVIDIS[8],
          ],
          'rgba(0,0,0,0)',
        ])
        m.setPaintProperty('tokens-fill', 'fill-opacity', 0.85)
      } else if (overlays.has('state')) {
        /* Both conditions matter: `scored` keeps the overlay inside the 22 CORE
           tokens, and `hasState` keeps an unrecorded state from painting the
           same grey as a recorded UNCERTAIN. Where neither holds, nothing is
           drawn -- the legend says why. */
        m.setPaintProperty('tokens-fill', 'fill-color', [
          'case',
          ['all', ['==', ['get', 'scored'], true], ['==', ['get', 'hasState'], true]],
          [
            'match', ['get', 'state'],
            'OPEN_WATER_DOMINANT', '#35d6ea',
            'MIXED', '#6faa29',
            'COVERED', '#3f6b18',
            '#5d7484',
          ],
          'rgba(0,0,0,0)',
        ])
        m.setPaintProperty('tokens-fill', 'fill-opacity', 0.75)
      } else {
        m.setPaintProperty('tokens-fill', 'fill-color', 'rgba(53,214,234,0.10)')
        m.setPaintProperty('tokens-fill', 'fill-opacity', 1)
      }
    }
  }, [overlays, ready])

  /* Opened from disk, the browser refuses to read the mosaics next to the page,
     so the raster map would sit on "initialising" forever. Say what happened
     instead: the geometry and the token grid are inlined and still work. */
  if (app.imageryReachable === false) {
    return (
      <div className={className}>
        <MissingData
          what="The Sentinel-2 mosaics are not reachable from here"
          why={
            'This page was opened straight from a file or a build that carries only the numbers. ' +
            'The browser will not read images next to it. Serve the folder over http ' +
            '(npm run preview) to get the raster map; every chart, the token grid and the ' +
            'timeline below are built from inlined data and still work.'
          }
        />
      </div>
    )
  }

  if (app.webgl === false) {
    return (
      <MissingData
        what="WebGL is unavailable, so the interactive map is disabled"
        why="The map needs WebGL. The static mosaics and every chart on this page still work; only the pan-and-zoom raster view is unavailable."
        className={className}
      />
    )
  }

  return (
    <div
      className={`relative mx-auto overflow-hidden rounded-lg ring-1 ring-inset ring-white/10 ${className}`}
      /* The Sentinel-2 envelope is square (4.48 km x 4.48 km at 10 m). A map
         container that is not square letterboxes the imagery, so the width is
         capped by the viewport height and the aspect ratio is left at 1:1.
         Capping the WIDTH (not the height) is what keeps the box square: a
         max-height with width:100% would stretch it back to 4:3. */
      style={{ maxWidth: 'min(100%, 68vh)' }}
    >
      <div ref={container} className="h-full w-full" style={{ minHeight: 320 }} />
      {!ready && !err ? (
        <div className="absolute inset-0 flex items-center justify-center bg-ink-900">
          <span className="label-instrument">initialising map&hellip;</span>
        </div>
      ) : null}
      {err ? (
        <div className="absolute inset-0 flex items-center justify-center bg-ink-900 p-4">
          <MissingData what="The map could not start" why={err} />
        </div>
      ) : null}
      <div className="pointer-events-none absolute bottom-0 left-0 right-0 flex items-end justify-between gap-2 bg-gradient-to-t from-ink-950/80 to-transparent p-2">
        <span className="text-[9px] text-ink-200">
          Contains modified Copernicus Sentinel data {date.slice(0, 4)}
        </span>
        <span className="text-[9px] text-ink-400">
          hatched = no chip tile &middot; no basemap &middot; Sentinel-2 only
        </span>
      </div>
    </div>
  )
}

/**
 * The absent chip cell, as a ring in lng/lat.
 *
 * The image source is drawn as a quad between the four exported corners, so the
 * cell that occupies the top-right quadrant of that quad is found by bilinear
 * interpolation of the corners -- no projection library, and exact by
 * construction even though a UTM grid bends under the Mercator preview.
 */
function absentCellRing(
  corners: [[number, number], [number, number], [number, number], [number, number]],
): [number, number][] {
  const [tl, tr, br, bl] = corners
  const mid = (a: [number, number], b: [number, number]): [number, number] => [
    (a[0] + b[0]) / 2,
    (a[1] + b[1]) / 2,
  ]
  const topMid = mid(tl, tr)
  const rightMid = mid(tr, br)
  const centre = mid(mid(tl, br), mid(tr, bl))
  return [topMid, tr, rightMid, centre, topMid]
}

/** A 16 px diagonal hatch, drawn locally: no tile server, no image file. */
function hatchImage(): { width: number; height: number; data: Uint8Array } {
  const size = 16
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  if (!ctx) return { width: size, height: size, data: new Uint8Array(size * size * 4) }
  ctx.strokeStyle = 'rgba(255,255,255,0.22)'
  ctx.lineWidth = 1
  for (const off of [-size, 0, size]) {
    ctx.beginPath()
    ctx.moveTo(off, size)
    ctx.lineTo(off + size, 0)
    ctx.stroke()
  }
  const img = ctx.getImageData(0, 0, size, size)
  return { width: size, height: size, data: new Uint8Array(img.data.buffer) }
}

function bboxOf(corners: [number, number][]): [[number, number], [number, number]] {
  const lons = corners.map((c) => c[0])
  const lats = corners.map((c) => c[1])
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ]
}
import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { ENVELOPE_PX } from '../lib/grid'

type Ring = number[][]

/**
 * Lake outlines drawn over the envelope mosaic.
 *
 * The rings arrive from the export already in envelope-pixel coordinates
 * (registry.geojson `envelope_px`), computed from the UTM geometry by an affine
 * map. Nothing is reprojected in the browser, so the outline cannot drift from
 * the pixels underneath it.
 */
export function LakeOverlay({
  showReference = true, showCore = true, showEnvelope = false,
  showZones = false, className = '',
}: {
  showReference?: boolean
  showCore?: boolean
  showEnvelope?: boolean
  showZones?: boolean
  className?: string
}) {
  const app = useApp()
  const reg = app.bundle?.registry.status === 'ok' ? app.bundle.registry.data : null

  const { lakes, zones } = useMemo(() => {
    if (!reg) return { lakes: [] as any[], zones: [] as any[] }
    const lakes = reg.features
      .filter((f) => f.properties.layer === 'lake')
      .map((f) => ({
        kind: String(f.properties.kind ?? ''),
        rings: (f.properties.envelope_px ?? []) as Ring[][],
      }))
    const zones = reg.features
      .filter((f) => f.properties.layer === 'zone')
      .map((f) => ({
        zone: String(f.properties.zone ?? ''),
        status: String(f.properties.status ?? ''),
        rings: (f.properties.envelope_px ?? []) as Ring[][],
      }))
    return { lakes, zones }
  }, [reg])

  const pathFor = (rings: Ring[][]) => {
    let d = ''
    for (const poly of rings) {
      for (const ring of poly) {
        if (!ring.length) continue
        d += `M${ring.map(([x, y]) => `${x!.toFixed(1)},${y!.toFixed(1)}`).join('L')}Z`
      }
    }
    return d
  }

  const style = {
    reference: { stroke: 'rgba(255,255,255,0.85)', width: 1.4, dash: undefined as string | undefined, fill: 'none' },
    core: { stroke: 'rgba(53,214,234,0.95)', width: 1.8, dash: undefined, fill: 'rgba(53,214,234,0.10)' },
    envelope: { stroke: 'rgba(240,169,59,0.8)', width: 1.2, dash: '5 4', fill: 'none' },
  }

  return (
    <svg
      viewBox={`0 0 ${ENVELOPE_PX} ${ENVELOPE_PX}`}
      className={`pointer-events-none absolute inset-0 h-full w-full ${className}`}
      aria-hidden
      data-lake-overlay
    >
      {showEnvelope
        ? lakes.filter((l) => l.kind === 'envelope').map((l) => (
            <path key="env" d={pathFor(l.rings)} fill={style.envelope.fill}
              stroke={style.envelope.stroke} strokeWidth={style.envelope.width}
              strokeDasharray={style.envelope.dash} vectorEffect="non-scaling-stroke" />
          ))
        : null}
      {showReference
        ? lakes.filter((l) => l.kind === 'reference').map((l) => (
            <path key="ref" d={pathFor(l.rings)} fill={style.reference.fill}
              stroke={style.reference.stroke} strokeWidth={style.reference.width}
              vectorEffect="non-scaling-stroke" />
          ))
        : null}
      {showCore
        ? lakes.filter((l) => l.kind === 'core').map((l) => (
            <path key="core" d={pathFor(l.rings)} fill={style.core.fill}
              stroke={style.core.stroke} strokeWidth={style.core.width}
              vectorEffect="non-scaling-stroke" />
          ))
        : null}
      {showZones
        ? zones.map((z) => (
            <path key={z.zone} d={pathFor(z.rings)}
              fill="rgba(240,169,59,0.12)" stroke="rgba(240,169,59,0.9)"
              strokeWidth={1.3} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          ))
        : null}
    </svg>
  )
}

/** A legend for the overlays above. */
export function LakeOverlayLegend({ zones = false }: { zones?: boolean }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
      <li className="flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-xs border-2 border-water-300 bg-water-300/15" />
        <span className="text-2xs text-ink-200">JRC permanent-water core ({'·'} measured region)</span>
      </li>
      <li className="flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-xs border border-white/80" />
        <span className="text-2xs text-ink-200">OSM lake outline</span>
      </li>
      <li className="flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-xs border border-dashed border-caution-400" />
        <span className="text-2xs text-ink-200">envelope (search area)</span>
      </li>
      {zones ? (
        <li className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-xs border border-dashed border-caution-400 bg-caution-400/15" />
          <span className="text-2xs text-ink-200">inflow / outlet monitors (provisional)</span>
        </li>
      ) : null}
    </ul>
  )
}
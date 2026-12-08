import { useEffect, useMemo, useState } from 'react'
import { useApp } from '../../state/AppState'
import { SceneImage } from '../../components/SceneImage'
import { LakeOverlay, LakeOverlayLegend } from '../../components/LakeOverlay'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { Badge } from '../../components/Badge'
import { Callout } from '../../components/Callout'
import { useCountUp } from '../../hooks/useCountUp'
import { pct, qcLabel } from '../../lib/format'

/**
 * S2: quality control.
 *
 * Three things happen here, all from real values:
 *   1. the lake polygon is drawn over a real scene
 *   2. the index-derived mask sweeps in (NOT the SCL -- see below)
 *   3. the clear fraction counts up, and three real scenes are shown by tier
 *
 * The SCL caveat is stated in the panel rather than hidden: no SCL raster
 * exists on disk, so the sweeping mask is computed from the chip's own bands
 * with the pipeline's water-like rule. Cloud is shown as a NUMBER, from the
 * real SCL class fractions, which do exist.
 */
export function QcPanel() {
  const app = useApp()
  const reduced = app.reduced
  const date = app.date ?? ''
  const [sweep, setSweep] = useState(reduced ? 1 : 0)

  useEffect(() => {
    if (reduced) { setSweep(1); return }
    setSweep(0)
    const id = window.setTimeout(() => setSweep(1), 120)
    return () => window.clearTimeout(id)
  }, [date, reduced])

  const scenes = app.bundle?.scenes.status === 'ok' ? app.bundle.scenes.data : null
  const current = useMemo(
    () => scenes?.scenes.find((s) => s.date === date) ?? null,
    [scenes, date],
  )
  const clear = useCountUp(current?.lake_clear_fraction ?? null, 900, !reduced)

  /* three real scenes, one per tier, chosen deterministically */
  const trio = useMemo(() => {
    if (!scenes) return []
    const acc = scenes.scenes.find((s) => s.qc_status === 'ACCEPT_ALERT')
    const bas = scenes.scenes.find((s) => s.qc_status === 'ACCEPT_BASELINE')
    const rej = scenes.scenes.find((s) => s.qc_status === 'REJECT' && s.qc_reason)
    return [bas, acc, rej].filter(Boolean) as typeof scenes.scenes
  }, [scenes])

  return (
    <div className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-lg ring-1 ring-inset ring-white/10">
        <SceneImage date={date} kind="true" showAttribution={false} markAbsentCell className="aspect-square" />
        {/* the index mask sweeps across. Kept at 40% so the imagery stays legible
            underneath: the mask is an index classification of the WHOLE envelope,
            including land, not a lake mask. */}
        <div
          className="absolute inset-0"
          style={{
            clipPath: `inset(0 ${100 - sweep * 100}% 0 0)`,
            transition: reduced ? 'none' : 'clip-path 1100ms cubic-bezier(0.16,1,0.3,1)',
          }}
        >
          <img
            src={`data/imagery/${date}_mask.webp`}
            alt=""
            aria-hidden
            className="h-full w-full object-cover opacity-40 mix-blend-screen"
          />
        </div>
        <LakeOverlay showReference showCore />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-ink-950/85 to-transparent px-2 pb-1 pt-6">
          <span className="text-2xs text-ink-200">Contains modified Copernicus Sentinel data {date.slice(0, 4)}</span>
        </div>
        <div className="absolute right-2 top-2 flex flex-col items-end gap-1">
          <Badge kind="real">Real scene</Badge>
          <span className="chip badge-schematic" title="this mask is computed from the chip bands, not from the Sentinel-2 Scene Classification Layer">
            mask: index-derived, not SCL
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="panel p-3">
          <div className="label-instrument">clear fraction over the lake</div>
          <div className="value-data mt-1 text-2xl text-water-200">
            {pct(clear, 1)}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <ProvenanceChip metric="clear_fraction" />
          </div>
        </div>
        <div className="panel p-3">
          <div className="label-instrument">cloud + shadow (SCL, over polygon)</div>
          <div className="value-data mt-1 text-2xl text-ink-050">
            {pct(
              current
                ? (current.scl_fractions.cloud_low ?? 0) + (current.scl_fractions.cloud_med ?? 0) +
                  (current.scl_fractions.cloud_hi ?? 0) + (current.scl_fractions.shadow ?? 0) +
                  (current.scl_fractions.cirrus ?? 0)
                : null,
              1,
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <ProvenanceChip metric="cloud" />
          </div>
        </div>
      </div>

      <LakeOverlayLegend />

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {trio.map((s) => (
          <div key={s.scene_id} className="panel p-2.5">
            <div className="flex items-center justify-between gap-1">
              <span className="label-instrument">{qcLabel(s.qc_status)}</span>
              <span className="value-data text-2xs text-ink-300">{s.date}</span>
            </div>
            {s.has_chip ? (
              <div className="relative mt-2 overflow-hidden rounded-sm">
                <SceneImage date={s.date} kind="true" showAttribution={false} className="aspect-[4/3]" />
                <LakeOverlay showReference showCore={false} />
              </div>
            ) : (
              <div
                className="mt-2 flex aspect-[4/3] flex-col items-center justify-center rounded-sm border border-dashed border-white/12 p-2 text-center"
                data-no-chip={s.date}
              >
                <span className="label-instrument text-ink-400">no chip cut</span>
                <span className="mt-1 text-2xs leading-snug text-ink-400">
                  rejected before chipping, so no image exists
                </span>
              </div>
            )}
            <div className="mt-1.5 text-2xs leading-snug text-ink-300">
              {s.qc_reason}
            </div>
            <div className="value-data mt-1 text-2xs text-ink-400">
              cloud {pct(s.tile_cloud_pct === null ? null : s.tile_cloud_pct / 100, 0)} &middot;
              obscured {pct(s.scl_obscured, 1)}
            </div>
          </div>
        ))}
      </div>

      <Callout tone="info" eyebrow="Why this matters" title="Cloud is the binding constraint">
        Rejected scenes are rejected <em>before</em> chipping, which is why they have no image to
        show. On average a usable look at this lake arrives roughly every three weeks. The monthly
        availability below is the honest picture of that.
      </Callout>
    </div>
  )
}
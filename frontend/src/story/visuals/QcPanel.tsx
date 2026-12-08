import { useEffect, useMemo, useRef, useState } from 'react'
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
/**
 * What the rejections are actually made of, read off the inventory rather than
 * asserted.
 *
 * Phase 3's own thresholds live in `phase3/scene_pipeline.py` and were never
 * exported to the UI, and inventing a number here would be exactly the kind of
 * decoration this app is not allowed to add. So two things are measured from the
 * shipped scenes instead:
 *
 *   * the boundary -- the highest obscured fraction that was ACCEPTED and the
 *     lowest that was REJECTED. On this inventory those are 0.236 and 0.250:
 *     disjoint, which is the point, since no accepted pass is worse than a
 *     rejected one.
 *   * the composition -- the mean share of each obscuring SCL class across the
 *     rejected passes, so the claim "cloud is the binding constraint" is a
 *     measurement rather than a slogan.
 */
type QcRow = {
  qc_status: string
  scl_obscured: number | null
  scl_fractions?: Record<string, number | null>
}

/** The SCL classes that count as obscured, and how to name them in prose. */
const OBSCURING = [
  ['cloud_hi', 'high cloud'],
  ['cloud_med', 'medium cloud'],
  ['cirrus', 'cirrus'],
  ['shadow', 'shadow'],
  ['cloud_low', 'low cloud'],
  ['nodata', 'no data'],
] as const

function useRejectShape(scenes: QcRow[] | null) {
  return useMemo(() => {
    if (!scenes?.length) return null
    let worstAccepted = -Infinity
    let bestRejected = Infinity
    const sums: Record<string, number> = {}
    let n = 0
    for (const s of scenes) {
      if (s.scl_obscured !== null) {
        if (s.qc_status === 'REJECT') bestRejected = Math.min(bestRejected, s.scl_obscured)
        else worstAccepted = Math.max(worstAccepted, s.scl_obscured)
      }
      if (s.qc_status !== 'REJECT' || !s.scl_fractions) continue
      n += 1
      for (const [k] of OBSCURING) sums[k] = (sums[k] ?? 0) + (s.scl_fractions[k] ?? 0)
    }
    if (!Number.isFinite(worstAccepted) || !Number.isFinite(bestRejected)) return null
    /* The two or three classes that actually do the rejecting, as means. */
    const top = OBSCURING
      .map(([k, label]) => ({ label, mean: n ? (sums[k] ?? 0) / n : 0 }))
      .filter((c) => c.mean >= 0.02)
      .sort((a, b) => b.mean - a.mean)
    const parts = top.map((c) => `${c.label} ${(c.mean * 100).toFixed(0)}%`)
    const composition = parts.length <= 1
      ? parts.join('')
      : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`
    return { worstAccepted, bestRejected, composition, nReject: n }
  }, [scenes])
}

/** A single measured fraction, with the observed boundary marked. */
function ObscuredMeter({
  value, boundary,
}: {
  value: number | null
  boundary: { worstAccepted: number; bestRejected: number } | null
}) {
  if (value === null) {
    return <span className="value-data text-2xs text-ink-400">obscured not recorded</span>
  }
  const pctOf = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`
  return (
    <div>
      <div className="label-instrument text-ink-300">obscured over polygon</div>
      <div className="relative mt-1 h-2.5 overflow-hidden rounded-xs bg-white/6">
        <span className="absolute inset-y-0 left-0 bg-drift-400/80" style={{ width: pctOf(value) }} />
        {/* the boundary the data shows, not a rule quoted from elsewhere */}
        {boundary ? (
          <span
            className="absolute inset-y-0 w-px bg-ink-050/70"
            style={{ left: pctOf(boundary.bestRejected) }}
            title={`the worst accepted pass is ${(boundary.worstAccepted * 100).toFixed(1)}%; the best rejected is ${(boundary.bestRejected * 100).toFixed(1)}%`}
          />
        ) : null}
      </div>
      <div className="value-data mt-0.5 text-2xs text-ink-200">{pct(value, 1)}</div>
    </div>
  )
}

export function QcPanel() {
  const app = useApp()
  const reduced = app.reduced
  const date = app.date ?? ''
  const [sweep, setSweep] = useState(reduced ? 1 : 0)
  const mapRef = useRef<HTMLDivElement>(null)
  const [mapVisible, setMapVisible] = useState(false)

  /**
   * The sweep used to start on mount. LazyMount mounts a visual 600 px before
   * it scrolls in, so the 1.1 s sweep finished while the panel was still
   * off-screen: by the time the reader reached S2 the mask was already fully
   * revealed and the animation they were promised never visibly ran. It now
   * waits until the map itself is on screen (and replays if the reader leaves
   * and comes back), which is the only time the animation can be seen.
   */
  useEffect(() => {
    if (reduced) { setSweep(1); return }
    const el = mapRef.current
    if (!el || !('IntersectionObserver' in window)) { setSweep(1); return }
    const io = new IntersectionObserver((ents) => {
      for (const e of ents) setMapVisible(e.isIntersecting)
    }, { threshold: 0.4 })
    io.observe(el)
    return () => io.disconnect()
  }, [reduced])

  useEffect(() => {
    if (reduced) { setSweep(1); return }
    if (!mapVisible) { setSweep(0); return }
    setSweep(0)
    const id = window.setTimeout(() => setSweep(1), 120)
    return () => window.clearTimeout(id)
  }, [date, mapVisible, reduced])

  const scenes = app.bundle?.scenes.status === 'ok' ? app.bundle.scenes.data : null
  const current = useMemo(
    () => scenes?.scenes.find((s) => s.date === date) ?? null,
    [scenes, date],
  )
  const clear = useCountUp(current?.lake_clear_fraction ?? null, 900, !reduced)
  const shape = useRejectShape(scenes?.scenes ?? null)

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
      <div ref={mapRef} className="relative overflow-hidden rounded-lg ring-1 ring-inset ring-white/10">
        <SceneImage date={date} kind="true" showAttribution={false} markAbsentCell className="aspect-square" />
        {/* the index mask sweeps across. Kept at 40% so the imagery stays legible
            underneath: the mask is an index classification of the WHOLE envelope,
            including land, not a lake mask. */}
        <div
          data-qc-mask
          data-sweep={sweep}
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
              /* The tile has no image because none exists: this pass failed
                 quality control, so it was never chipped. Rather than leave an
                 empty hole, the space carries the measurement that rejected it,
                 drawn against the boundary the data itself shows. Nothing is
                 drawn here that was not measured. */
              <div
                className="mt-2 flex aspect-[4/3] flex-col justify-center gap-2 rounded-sm border border-dashed border-drift-400/30 bg-drift-400/5 p-2.5 text-left"
                data-no-chip={s.date}
              >
                <span className="label-instrument text-drift-300">
                  no chip cut &mdash; rejected before chipping
                </span>
                <ObscuredMeter value={s.scl_obscured} boundary={shape} />
                <span className="text-[10px] leading-snug text-ink-400">
                  No image can be shown for this pass, because the rejection
                  happened before any pixels were cut.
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
        show &mdash; the empty tile is the finding, not a missing asset. Across the{' '}
        {shape?.nReject ?? scenes?.counts.by_qc.REJECT ?? 0} rejected passes the obscured fraction
        averages out as {shape ? shape.composition : '&mdash;'}, so the constraint really is cloud
        and the shadow it casts. The white line on that tile is where the inventory itself divides:
        the worst accepted pass is {shape ? pct(shape.worstAccepted, 1) : '&mdash;'} obscured and the
        best rejected one is {shape ? pct(shape.bestRejected, 1) : '&mdash;'}. On average a usable look
        at this lake arrives roughly every three weeks; the monthly availability below is the honest
        picture of that.
      </Callout>
    </div>
  )
}
import { useEffect, useMemo, useState } from 'react'
import { useApp } from '../../state/AppState'
import { TokenCanvas } from '../../components/TokenCanvas'
import { Badge } from '../../components/Badge'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { int } from '../../lib/format'

/** A strip of a REAL 768-value embedding, coloured by signed value. */
function VectorStrip({ values }: { values: number[] }) {
  const max = Math.max(...values.map((v) => Math.abs(v)), 1e-6)
  return (
    <div className="flex h-8 w-full items-stretch gap-0 overflow-hidden rounded-xs" aria-hidden>
      {values.map((v, i) => {
        const t = Math.abs(v) / max
        const colour = v >= 0 ? '53,214,234' : '255,61,139'
        return (
          <span
            key={i}
            className="flex-1"
            style={{ background: `rgba(${colour},${0.12 + 0.88 * t})` }}
            title={`dim ${i}: ${v.toFixed(4)}`}
          />
        )
      })}
    </div>
  )
}

/**
 * S5: TerraMind.
 *
 * The model block is SCHEMATIC -- it is a labelled diagram, not a depiction of
 * the network. What is real is everything around it: the 768-value strips are
 * actual stored embeddings, the token count and dimensions come from the
 * manifest, and the mosaic is a PCA of the real tensors.
 *
 * The causal step the viewer should take away is stated as a caption, not
 * implied by the animation: similar surface type produces similar vectors, so
 * similar colour means similar surface.
 *
 * `data-stage` on the root is a deliberate test hook: the reveal ends at 3, and
 * a test asserts it gets there. It is here because the reveal is keyed to the
 * app-wide date, so anything that keeps moving the date -- a hero animation that
 * never stops, say -- silently resets it forever and the panel reads "awaiting"
 * with no visible cause.
 */
export function ModelBlock() {
  const app = useApp()
  const reduced = app.reduced
  const date = app.date ?? ''
  const dateIndex = app.dateIndex
  const [stage, setStage] = useState(reduced ? 3 : 0)

  const viz = app.bundle?.viz.status === 'ok' ? app.bundle.viz.data : null
  const sample = useMemo(() => {
    if (!viz || viz.sample_vectors.length === 0) return null
    const exact = viz.sample_vectors.find((s) => s.date === date)
    return exact ?? viz.sample_vectors[0]!
  }, [viz, date])

  useEffect(() => {
    if (reduced) { setStage(3); return }
    setStage(0)
    const ts = [
      window.setTimeout(() => setStage(1), 400),
      window.setTimeout(() => setStage(2), 1500),
      window.setTimeout(() => setStage(3), 2600),
    ]
    return () => ts.forEach(window.clearTimeout)
  }, [reduced, date])

  const evr = viz?.explained_variance_ratio ?? []

  return (
    <div className="flex flex-col gap-3" data-model-block data-stage={stage}>
      {/* the model block */}
      <div className="relative overflow-hidden rounded-lg border border-white/10 bg-ink-900 p-3">
        <div className="absolute right-2 top-2">
          <Badge kind="schematic">Schematic</Badge>
        </div>

        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
          {/* tokens in */}
          <div className="flex flex-col items-center gap-1">
            <div className="label-instrument">196 tokens</div>
            <svg viewBox="0 0 84 84" className="w-16" aria-hidden>
              {Array.from({ length: 196 }, (_, i) => {
                const r = Math.floor(i / 14)
                const c = i % 14
                const on = stage >= 1
                return (
                  <rect key={i} x={c * 6} y={r * 6} width={5} height={5} rx={1}
                    fill={on ? '#35d6ea' : '#2a3c4a'}
                    fillOpacity={on ? 0.35 + 0.65 * (i % 7) / 6 : 0.6}
                    style={{ transition: reduced ? 'none' : `fill 400ms ${(i % 30) * 8}ms` }} />
                )
              })}
            </svg>
          </div>

          {/* the block */}
          <div className="flex flex-col items-center gap-1">
            <div
              className="rounded-md border border-dashed border-ink-300/60 bg-ink-800/60 px-3 py-4 text-center"
              style={{ boxShadow: stage >= 1 ? '0 0 40px -12px rgba(53,214,234,0.5)' : 'none' }}
            >
              <div className="label-instrument text-ink-200">frozen model</div>
              <div className="mt-1 font-display text-sm text-ink-050">TerraMind</div>
              <div className="text-2xs text-ink-300">1.0 Base</div>
              <div className="mt-1 value-data text-2xs text-water-200">87.3M params</div>
            </div>
            <div className="label-instrument">no training here</div>
          </div>

          {/* vectors out */}
          <div className="flex flex-col items-center gap-1">
            <div className="label-instrument">768 numbers</div>
            {stage >= 2 && sample ? (
              <VectorStrip values={sample.values} />
            ) : (
              <div className="h-8 w-full rounded-xs bg-white/4" />
            )}
            <div className="value-data text-2xs text-ink-300">
              {stage >= 2 && sample ? `token ${sample.token_index} · L2 norm ${sample.l2_norm.toFixed(2)}` : 'awaiting'}
            </div>
          </div>
        </div>
      </div>

      {/* the mosaic */}
      <div>
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="label-instrument">the same tokens, coloured by their embedding</span>
          <span className="value-data text-2xs text-ink-300">
            PCA {evr.length}d &middot; {evr.map((v) => `${(v * 100).toFixed(0)}%`).join(' / ')} variance
          </span>
        </div>
        <TokenCanvas date={date} dateIndex={dateIndex} mode="pca" opacity={0.88} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <ProvenanceChip metric="model" />
        <ProvenanceChip metric="embedding_pca" />
        <span className="text-2xs text-ink-300">
          {viz ? int(viz.model_n_params) : '—'} parameters &middot; {viz?.model ?? ''} &middot; weights frozen, never fine-tuned
        </span>
      </div>

      <p className="text-xs leading-relaxed text-ink-300">
        <span className="text-ink-100">Similar surface type means similar colour.</span>{' '}
        Each 160 m token becomes 768 numbers; tokens that describe similar surfaces land near each
        other, so the PCA colours cluster the lake&rsquo;s water, its vegetation-like cover and the
        surrounding city into distinct hues. The explained variance above is modest
        ({evr.length ? (evr.reduce((a, b) => a + b, 0) * 100).toFixed(0) : '?'}% in three
        components), so the mosaic compresses a lot into a little: read it as a map of
        <em> similarity</em>, not of classes.
      </p>
    </div>
  )
}
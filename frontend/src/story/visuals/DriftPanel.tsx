import { useMemo, useState } from 'react'
import { useApp } from '../../state/AppState'
import { TokenCanvas } from '../../components/TokenCanvas'
import { TokenInspector } from '../../components/TokenInspector'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { Badge } from '../../components/Badge'
import { RampLegend } from '../../components/LegendBar'
import { SceneImage } from '../../components/SceneImage'
import { dateShort, num } from '../../lib/format'
import { useThresholds } from '../../lib/thresholds'

/**
 * S6: baseline and drift.
 *
 * The baseline bank is shown as real baseline scenes stacked behind the current
 * observation. The heatmap then blooms over the 22 scoring tokens, coloured on
 * a fixed cividis ramp, with the pipeline's declared 0.40 change threshold
 * marked on the legend rather than implied by a colour change.
 *
 * Clicking a token opens the inspector, which shows the actual nearest baseline
 * scenes the score was computed against.
 */
export function DriftPanel() {
  const app = useApp()
  const date = app.date ?? ''
  const tok = app.bundle?.tokens.status === 'ok' ? app.bundle.tokens.data : null
  const [selected, setSelected] = useState<number | null>(null)
  const th = useThresholds()

  const bank = useMemo(() => {
    if (!tok) return []
    const i = tok.dates.indexOf(date)
    if (i < 0) return []
    const k = tok.nearest_baseline.k
    const nTok = tok.encoding.n_tokens
    const set = new Set<number>()
    // the bank is whatever the nearest-neighbour lists draw from
    for (let j = 0; j < nTok; j++) {
      for (let kk = 0; kk < k; kk++) {
        const v = tok.nearest_baseline.scene_indices[(i * nTok + j) * k + kk]
        if (typeof v === 'number' && v >= 0) set.add(v)
      }
    }
    return [...set].map((v) => tok.dates[v]).filter((d): d is string => Boolean(d)).sort()
  }, [tok, date])

  const driftHere = useMemo(() => {
    if (!tok) return null
    const i = tok.dates.indexOf(date)
    if (i < 0) return null
    const nTok = tok.encoding.n_tokens
    let sum = 0, n = 0
    for (let j = 0; j < nTok; j++) {
      const raw = tok.drift_u16[i * nTok + j]
      if (raw !== undefined && raw !== 65535) { sum += raw / 10000; n++ }
    }
    return n ? sum / n : null
  }, [tok, date])

  return (
    <div className="flex flex-col gap-3">
      {/* the bank */}
      <div className="panel p-3">
        <div className="flex items-baseline justify-between gap-2">
          <span className="label-instrument">baseline bank used for {dateShort(date)}</span>
          <span className="value-data text-2xs text-ink-300">{bank.length} scenes</span>
        </div>
        <div className="mt-2 flex gap-1 overflow-x-auto pb-1 no-scrollbar">
          {bank.slice(0, 14).map((d) => (
            <div key={d} className="w-16 shrink-0">
              <SceneImage date={d} kind="true" showAttribution={false} thumb
                className="aspect-square" sizes="64px" />
              <div className="value-data mt-0.5 truncate whitespace-nowrap text-[9px] text-ink-400">{dateShort(d)}</div>
            </div>
          ))}
          {bank.length > 14 ? (
            <div className="flex w-16 shrink-0 items-center justify-center rounded-sm border border-dashed border-white/12 text-2xs text-ink-400">
              +{bank.length - 14}
            </div>
          ) : null}
        </div>
        <p className="mt-1.5 text-2xs leading-relaxed text-ink-400">
          A rolling trailing window: {`t−730d`} to {`t−15d`}, at least 8 scenes, drawn from
          the frozen baseline population. The bank never includes the scene being scored.
        </p>
      </div>

      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge kind="real">Real drift</Badge>
          <span className="value-data text-xs text-ink-200">
            mean drift {num(driftHere, 3)}
          </span>
        </div>
        <ProvenanceChip metric="drift" />
      </div>

      <TokenCanvas
        date={date} dateIndex={app.dateIndex} mode="drift" opacity={0.9} interactive
        onHoverToken={(t) => {
          if (!tok || !t || t.chipId !== tok.tokens[0]?.chip_id) return
          const found = tok.tokens.find((x) => x.tok_row === t.tokRow && x.tok_col === t.tokCol)
          if (found) setSelected(found.tok_index)
        }}
      />

      <div className="grid gap-2 sm:grid-cols-2">
        <RampLegend
          title="cosine drift"
          min={0} max={0.7}
          thresholds={[
            ...(th.driftElevated !== null ? [{ value: th.driftElevated, label: 'p95' }] : []),
            ...(th.driftChange !== null
              ? [{ value: th.driftChange, label: `change ${th.driftChange.toFixed(2)}`, color: 'var(--color-drift-300)' }]
              : []),
          ]}
        />
        <div className="text-2xs leading-relaxed text-ink-300">
          Only the 22 <span className="text-water-200">CORE</span> tokens are outlined and scored.
          {th.driftChange !== null && th.band ? (
            <>
              The threshold at {th.driftChange.toFixed(2)} is the midpoint of an empty band (
              {th.band[0]}&ndash;{th.band[1]}) in the baseline distribution &mdash; declared, not
              fitted. Every value inside that band is equally consistent with the baseline.
            </>
          ) : (
            'The drift thresholds were not exported, so none are drawn here.'
          )}
        </div>
      </div>

      <TokenInspector tokIndex={selected} date={date} />
    </div>
  )
}
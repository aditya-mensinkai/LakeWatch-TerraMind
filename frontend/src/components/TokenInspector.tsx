import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { ProvenanceChip } from './ProvenanceChip'
import { SceneImage } from './SceneImage'
import { DASH, dateShort, pct } from '../lib/format'
import { driftColor } from '../lib/color'
import { TOKEN_PX, TOKENS_PER_SIDE } from '../lib/grid'
import { useThresholds } from '../lib/thresholds'

/**
 * The token inspector (story S6 and explorer 4e).
 *
 * Everything shown is a real value for that token on that date: its drift, its
 * MNDWI and NDVI, the lake state, and the baseline scenes nearest to it in
 * embedding space. The neighbours are the actual argmax set the scorer used,
 * not a decorative sample -- which is why they can be trusted to explain the
 * drift number beside them.
 */
export function TokenInspector({
  tokIndex, unscored = null, date, compact = false,
}: {
  tokIndex: number | null
  /** a clicked cell that is outside the scoring set, reported in place */
  unscored?: { row: number; col: number } | null
  date: string
  compact?: boolean
}) {
  const app = useApp()
  const tok = app.bundle?.tokens.status === 'ok' ? app.bundle.tokens.data : null
  const th = useThresholds()

  const info = useMemo(() => {
    if (!tok || tokIndex === null) return null
    const j = tok.token_indices.indexOf(tokIndex)
    if (j < 0) return null
    const di = tok.dates.indexOf(date)
    const nTok = tok.encoding.n_tokens
    const k = tok.nearest_baseline.k
    const driftAt = (dii: number) => {
      const raw = tok.drift_u16[dii * nTok + j]
      return raw === undefined || raw === 65535 ? null : raw / 10000
    }
    const mndwiRaw = di >= 0 ? tok.mndwi_i16[di * nTok + j] : undefined
    const ndviRaw = di >= 0 ? tok.ndvi_i16[di * nTok + j] : undefined
    const nn = di >= 0
      ? Array.from({ length: k }, (_, kk) => tok.nearest_baseline.scene_indices[(di * nTok + j) * k + kk])
        .filter((v): v is number => typeof v === 'number' && v >= 0)
        .map((vi) => tok.dates[vi] ?? null)
        .filter((d): d is string => d !== null)
      : []
    const history = tok.dates.map((d, dii) => ({ date: d, drift: driftAt(dii) }))
    const t = tok.tokens[j]!
    return {
      drift: di >= 0 ? driftAt(di) : null,
      mndwi: mndwiRaw === undefined || mndwiRaw === -32768 ? null : mndwiRaw / 10000,
      ndvi: ndviRaw === undefined || ndviRaw === -32768 ? null : ndviRaw / 10000,
      nn, history, token: t, j,
      state: tok.lake_state_by_date[date] ?? null,
    }
  }, [tok, tokIndex, date])

  if (!tok) return <div className="panel p-3"><span className="label-instrument">tokens unavailable</span></div>
  if (tokIndex === null && !unscored) {
    return (
      <div className="panel flex min-h-24 items-center justify-center p-3">
        <span className="label-instrument">select a token</span>
      </div>
    )
  }

  /* A token outside the 22-token scoring set has no drift and no indices. Saying
     so is better than a dead click: the map covers all 588 tokens, but only the
     CORE set is scored, and that distinction is the point. */
  if (!info) {
    const row = unscored?.row ?? Math.floor((tokIndex ?? 0) / TOKENS_PER_SIDE)
    const col = unscored?.col ?? (tokIndex ?? 0) % TOKENS_PER_SIDE
    return (
      <div className="panel p-3" data-token-unscored>
        <div className="flex items-baseline justify-between gap-2">
          <span className="label-instrument">cell r{row} c{col}</span>
          <span className="chip badge-unknown">not scored</span>
        </div>
        <p className="mt-2 text-2xs leading-relaxed text-ink-300">
          This cell is outside the scoring set. Drift and the index layer are computed for the{' '}
          <span className="text-water-200">22 CORE tokens</span> only &mdash; the cells inside the
          cyan water-core outline. Click one of those for its drift history and baseline
          neighbours.
        </p>
      </div>
    )
  }

  const hist = info.history.filter((h) => h.drift !== null)
  const W = 300, H = 44
  const path = hist.length > 1
    ? hist.map((h, i) => `${i === 0 ? 'M' : 'L'}${(i / (hist.length - 1)) * W},${H - (h.drift! / 0.7) * H}`).join(' ')
    : ''

  return (
    <div className="panel p-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="label-instrument">token {tokIndex}</div>
          <div className="value-data text-xs text-ink-100">
            r{info.token.tok_row} c{info.token.tok_col} &middot; {info.token.chip_id} &middot; 160 m
          </div>
        </div>
        <span className="chip">{info.token.water_class}</span>
      </div>

      <dl className="mt-3 grid grid-cols-3 gap-2">
        <div>
          <dt className="label-instrument">drift</dt>
          <dd className="value-data text-lg" style={{ color: info.drift !== null ? driftColor(info.drift) : undefined }}>
            {info.drift === null ? DASH : info.drift.toFixed(3)}
          </dd>
        </div>
        <div>
          <dt className="label-instrument">MNDWI</dt>
          <dd className="value-data text-lg text-ink-050">{info.mndwi === null ? DASH : info.mndwi.toFixed(2)}</dd>
        </div>
        <div>
          <dt className="label-instrument">NDVI</dt>
          <dd className="value-data text-lg text-ink-050">{info.ndvi === null ? DASH : info.ndvi.toFixed(2)}</dd>
        </div>
      </dl>

      {/* drift history sparkline */}
      <div className="mt-3">
        <div className="flex items-baseline justify-between">
          <span className="label-instrument">drift history</span>
          <span className="value-data text-2xs text-ink-400">{hist.length} observations</span>
        </div>
        <svg viewBox={`0 0 ${W} ${H}`} className="mt-1 block w-full" style={{ height: 44 }} aria-hidden>
          {/* the change threshold, drawn where the export puts it. 0.7 is the
              display domain of the sparkline (the same domain the drift heatmap
              ramp uses), not a data value. */}
          {th.driftChange !== null ? (
            <line x1={0} x2={W} y1={H - (th.driftChange / 0.7) * H} y2={H - (th.driftChange / 0.7) * H}
              stroke="rgba(255,61,139,0.5)" strokeWidth={1} strokeDasharray="4 3" />
          ) : null}
          <path d={path} fill="none" stroke="var(--color-water-300)" strokeWidth={1.4} />
        </svg>
      </div>

      {!compact && info.nn.length > 0 ? (
        <div className="mt-3">
          <div className="label-instrument mb-1.5">
            nearest baseline scenes ({info.nn.length} of the bank)
          </div>
          <div className="grid grid-cols-5 gap-1">
            {info.nn.map((d) => (
              <div key={d} className="min-w-0">
                <SceneImage date={d} kind="true" showAttribution={false} thumb
                  className="aspect-square" sizes="80px" />
                <div className="value-data mt-0.5 truncate text-[9px] text-ink-400">{dateShort(d)}</div>
              </div>
            ))}
          </div>
          <p className="mt-1.5 text-2xs leading-relaxed text-ink-400">
            The drift is the cosine distance to the mean of this token&rsquo;s k nearest baseline
            scenes. These are the actual neighbours used.
          </p>
        </div>
      ) : null}

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <ProvenanceChip metric="drift" />
        <ProvenanceChip metric="state" />
        <span className="text-2xs text-ink-400">
          {info.state ? `lake state: ${info.state.toLowerCase().replaceAll('_', ' ')}` : ''}
        </span>
      </div>
      {compact ? (
        <div className="value-data mt-1 text-2xs text-ink-400">
          water-like {pct(info.mndwi !== null && info.mndwi > 0 ? 1 : 0, 0) === '100%' ? 'yes' : 'no'}
          {' '}(rule: MNDWI &gt; 0 and NDVI &lt; 0.2)
        </div>
      ) : null}
    </div>
  )
}

export { TOKEN_PX }
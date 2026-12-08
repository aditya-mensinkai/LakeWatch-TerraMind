import { useEffect, useState } from 'react'
import type { z } from 'zod'
import type { AlertSample } from '../data/schemas'
import { loadRawJson } from '../data/load'
import { Badge } from './Badge'
import { ProvenanceChip } from './ProvenanceChip'
import { SEVERITY_COLOR } from '../lib/color'
import { dateLong, num, pct, humanState } from '../lib/format'

type Sample = z.infer<typeof AlertSample>

/**
 * S8 / 4h: an alert card.
 *
 * The card is assembled from a real payload produced by a dry run. It carries
 * the ILLUSTRATIVE REPLAY badge everywhere it appears, because nothing here was
 * validated and nothing was sent.
 *
 * The plain-language summary is shown first, then the numbers with intervals,
 * then -- on request -- the raw JSON. A viewer who stops at the summary and a
 * reviewer who reads the JSON are looking at the same alert.
 */
export function AlertCard({
  sample, compact = false, defaultOpen = false,
}: {
  sample: Sample
  compact?: boolean
  defaultOpen?: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  const [payload, setPayload] = useState<Record<string, unknown> | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const sev = SEVERITY_COLOR[sample.severity] ?? 'var(--color-ink-300)'

  /* The payload is fetched on mount, not when the JSON is revealed.
     The three headline numbers -- open water, drift, state -- live inside
     `payload.metrics`, so gating the fetch on `open` meant the card showed three
     em-dashes and no explanation until a viewer happened to press "show JSON
     payload". The evidence was there and simply was not being read. */
  useEffect(() => {
    if (payload || !sample.payload) return
    loadRawJson<Record<string, unknown>>(sample.payload).then(setPayload).catch((e) => setErr(String(e)))
  }, [payload, sample.payload])

  const metrics = (payload?.metrics ?? {}) as Record<string, any>
  const owf = metrics.open_water_fraction
  const drift = metrics.drift

  /* Exported alert paths are relative to `data/` -- the same convention
     `loadRawJson` uses. Used as a raw `src` they resolve against the site root
     instead, so every quicklook 404'd and the card showed a broken image. */
  const quicklook = sample.quicklook?.true_colour
    ? `data/${sample.quicklook.true_colour.replace(/^\/?data\//, '')}`
    : null

  /* While the payload is in flight say so. An em-dash in a value slot reads as
     "the pipeline produced nothing", which is a different and false claim. */
  const pending = err ? 'unavailable' : sample.payload ? 'reading…' : 'not in this sample'

  return (
    <article className="panel overflow-hidden p-0" data-alert-card={sample.alert_id}>
      <div className="h-1 w-full" style={{ background: sev }} />
      <div className="p-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="chip" style={{ color: sev, borderColor: sev }}>{sample.severity}</span>
              <span className="chip">{sample.status}</span>
              <span className="value-data text-2xs text-ink-400">{sample.alert_id}</span>
            </div>
            <h4 className="mt-1.5 text-sm font-semibold text-ink-050">
              {sample.kind === 'NO_ALERT' ? 'No alert' : sample.kind === 'NO_DATA' ? 'No usable observation' : sample.kind === 'RECOVERY' ? 'Water returning' : 'Change detected'}
              <span className="ml-2 text-2xs font-normal text-ink-300">{dateLong(sample.date)}</span>
            </h4>
          </div>
          <Badge kind="illustrative">Illustrative replay, not validation</Badge>
        </div>

        {/* plain language summary, verbatim from the exported sample */}
        <div className="mt-2 space-y-0.5">
          {sample.summary.split('\n').filter(Boolean).map((line, i) => (
            <p key={i} className="text-xs leading-relaxed text-ink-200">{line}</p>
          ))}
        </div>

        {!compact ? (
          <div className="mt-2 flex gap-2">
            {quicklook ? (
              <div className="flex-1">
                <img
                  src={quicklook}
                  alt={`Quick look, ${sample.date}`}
                  className="w-full rounded-sm ring-1 ring-inset ring-white/10"
                  loading="lazy"
                />
                <div className="mt-0.5 text-[9px] text-ink-400">
                  Contains modified Copernicus Sentinel data {sample.date.slice(0, 4)}
                </div>
              </div>
            ) : null}
            <dl className="flex-1 space-y-1.5">
              <div>
                <dt className="label-instrument">open water (core)</dt>
                <dd className="value-data text-sm text-water-300">
                  {owf ? pct(owf.value, 1) : pending}
                  {owf?.uncertainty ? (
                    <span className="ml-1 text-2xs text-ink-300">
                      [{pct(owf.uncertainty[0], 0)}, {pct(owf.uncertainty[1], 0)}]
                    </span>
                  ) : null}
                </dd>
              </div>
              <div>
                <dt className="label-instrument">drift</dt>
                <dd className="value-data text-sm text-drift-300">{drift ? num(drift.value, 3) : pending}</dd>
              </div>
              <div>
                <dt className="label-instrument">state</dt>
                <dd className="text-xs text-ink-100">
                  {metrics.baseline_comparison?.state
                    ? humanState(metrics.baseline_comparison.state)
                    : pending}
                  {typeof metrics.baseline_comparison?.delta === 'number' ? (
                    <span className="ml-1 text-2xs text-ink-300">
                      ({metrics.baseline_comparison.delta > 0 ? '+' : ''}
                      {num(metrics.baseline_comparison.delta, 2)} vs baseline)
                    </span>
                  ) : null}
                </dd>
              </div>
            </dl>
          </div>
        ) : null}

        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <ProvenanceChip metric="alerts" />
          <ProvenanceChip metric="open_water_frac" />
          {sample.rules_fired?.length ? (
            <span className="chip">fired: {sample.rules_fired.join(', ')}</span>
          ) : null}
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="chip hover:border-water-400/60 hover:text-water-200"
            aria-expanded={open}
          >
            {open ? 'hide JSON' : 'show JSON payload'}
          </button>
        </div>

        {open ? (
          <div className="mt-2">
            {err ? <div className="text-xs text-drift-300">{err}</div> : null}
            {payload ? (
              <pre className="max-h-64 overflow-auto rounded-sm bg-ink-950/70 p-2 text-[10px] leading-relaxed text-ink-200">
                {JSON.stringify(
                  {
                    alert_id: payload.alert_id,
                    kind: payload.kind,
                    severity: payload.severity,
                    status: payload.status,
                    rules_fired: payload.rules_fired,
                    metrics: payload.metrics,
                    data_age_days: payload.data_age_days,
                    confidence: payload.confidence,
                  },
                  null, 2,
                )}
              </pre>
            ) : (
              <span className="label-instrument">loading payload&hellip;</span>
            )}
          </div>
        ) : null}
      </div>
    </article>
  )
}
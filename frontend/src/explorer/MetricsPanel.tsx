import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { Stat } from '../components/Stat'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { DASH, dateLong, daysBetween, humanDays, humanState, pct } from '../lib/format'
import { SEVERITY_COLOR } from '../lib/color'
import { useThresholds } from '../lib/thresholds'

/**
 * 4c: the metrics panel.
 *
 * Every figure carries a provenance chip. Where the stored data has no interval
 * (the held-out table), the interval is omitted and says why, rather than being
 * shown as if it existed.
 *
 * "Data age" here means the gap since the previous usable observation, because
 * that is the only age that is defined for a scrubbed date. The alert-path
 * definition (days since the last usable scene at run time) is a different
 * number and is labelled as such in the alert card.
 */
export function MetricsPanel() {
  const app = useApp()
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
  const rules = app.bundle?.rules.status === 'ok' ? app.bundle.rules.data.config : null
  const alerts = app.bundle?.alerts.status === 'ok' ? app.bundle.alerts.data : null
  const th = useThresholds()

  const row = useMemo(() => ts?.series.find((r) => r.date === app.date) ?? null, [ts, app.date])

  const gapBefore = useMemo(() => {
    if (!ts || !row) return null
    const i = ts.series.findIndex((r) => r.date === row.date)
    if (i <= 0) return null
    return daysBetween(ts.series[i - 1]!.date, row.date)
  }, [ts, row])

  const alertHere = useMemo(() => {
    const list = (alerts?.heldout_replay as any)?.alerts ?? []
    return list.find((a: any) => a.date === app.date) ?? null
  }, [alerts, app.date])

  if (!ts || !row) {
    return <div className="panel p-4"><span className="label-instrument">no observation on this date</span></div>
  }

  const threshold = th.driftChange ?? (rules as any)?.drift?.deviation_threshold ?? null
  const driftShare = row.drift_mean !== null && threshold !== null ? (row.drift_mean >= threshold ? 1 : 0) : null
  const heldout = row.window === 'heldout'

  return (
    <div className="panel p-3">
      <div className="flex items-baseline justify-between gap-2">
        <span className="label-instrument">observation</span>
        <span className="value-data text-2xs text-ink-300">{dateLong(row.date)}</span>
      </div>

      <div className="mt-2 grid grid-cols-2 gap-3">
        <Stat
          label="core open water"
          value={pct(row.open_water_frac, 1)}
          tone="water"
          metric="open_water_frac"
          interval={row.ci_lo !== null && row.ci_hi !== null ? [row.ci_lo, row.ci_hi] : null}
          hint={heldout ? row.ci_method : undefined}
        />
        <Stat
          label="vegetation-like cover"
          value={pct(row.vegetation_like_frac, 1)}
          tone="veg"
          metric="vegetation_like_frac"
          hint={heldout ? 'no interval in the held-out table' : undefined}
        />
        <Stat
          label="embedding drift"
          value={row.drift_mean === null ? DASH : row.drift_mean.toFixed(3)}
          tone="drift"
          metric="drift"
          hint={
            row.drift_mean === null
              ? 'no bank of 8+ baseline scenes'
              : threshold === null
                ? 'change threshold not exported'
                : `change threshold ${threshold.toFixed(2)}`
          }
        />
        <Stat
          label="drift p90"
          value={row.drift_p90 === null ? DASH : row.drift_p90.toFixed(3)}
          metric="drift"
          hint={row.drift_p90 === null ? 'not stored for the held-out window' : undefined}
        />
        <Stat
          label="state"
          value={
            row.state
              ? humanState(row.state)
              : row.open_water_frac === null || th.stateOpen === null || th.stateMixed === null
                ? DASH
                : row.open_water_frac >= th.stateOpen
                  ? 'open water dominant'
                  : row.open_water_frac >= th.stateMixed
                    ? 'mixed'
                    : 'cover'
          }
          metric="state"
          hint={heldout ? 'from the held-out table' : 'derived from the frozen thresholds'}
        />
        <Stat
          label="gap before"
          value={gapBefore === null ? DASH : humanDays(gapBefore)}
          metric="gap_before"
          hint="days since the previous usable observation"
        />
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 border-t border-white/8 pt-2">
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">clear px</dt>
          <dd className="value-data text-2xs text-ink-100">{row.n_clear_px ?? DASH}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">blocks</dt>
          <dd className="value-data text-2xs text-ink-100">{row.n_blocks ?? DASH}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">scl obscured</dt>
          <dd className="value-data text-2xs text-ink-100">{pct(row.scl_obscured, 1)}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">baseline</dt>
          <dd className="value-data text-2xs text-ink-100">{row.processing_baseline ?? DASH}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">turbid flag</dt>
          <dd className="value-data text-2xs text-ink-100">
            {row.art_turbid_risk === null ? 'not stored' : row.art_turbid_risk ? 'set' : 'clear'}
          </dd>
        </div>
        <div className="flex items-baseline justify-between gap-2">
          <dt className="label-instrument">bright/cirrus</dt>
          <dd className="value-data text-2xs text-ink-100">
            {row.art_bright_risk === null ? 'not stored' : row.art_bright_risk ? 'set' : 'clear'}
          </dd>
        </div>
      </dl>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <ProvenanceChip metric="artifacts" label="flags" />
        <ProvenanceChip metric="n_clear_px" label="clear px" />
        <span className="text-2xs text-ink-400">
          each figure above carries its own source chip
        </span>
      </div>

      {alertHere ? (
        <div className="mt-2 rounded-sm border border-white/10 p-2">
          <div className="flex items-center gap-1.5">
            <span className="chip" style={{ color: SEVERITY_COLOR[alertHere.severity], borderColor: SEVERITY_COLOR[alertHere.severity] }}>
              {alertHere.severity}
            </span>
            <span className="value-data text-2xs text-ink-300">{alertHere.rule_id}</span>
            <span className="text-2xs text-ink-300">{alertHere.confidence}</span>
          </div>
          <p className="mt-1 text-2xs leading-snug text-ink-300">{alertHere.message}</p>
        </div>
      ) : (
        <p className="mt-2 text-2xs text-ink-400">
          {driftShare === null ? 'Drift not scored on this date.' : 'No rule fired on this observation.'}
        </p>
      )}
    </div>
  )
}
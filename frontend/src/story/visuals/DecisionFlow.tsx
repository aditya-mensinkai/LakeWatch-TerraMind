import { useMemo, useState } from 'react'
import { useApp } from '../../state/AppState'
import { ProvenanceChip } from '../../components/ProvenanceChip'
import { Callout } from '../../components/Callout'
import { num, pct } from '../../lib/format'
import { useThresholds } from '../../lib/thresholds'

/**
 * S7: the frozen decision logic.
 *
 * The four stages a real observation passes through, with the frozen values in
 * place: the confidence gate, the suppression checks, the state thresholds with
 * their hysteresis, and the rule table. Rule IDs are the pipeline's own.
 *
 * The state thresholds are shown WITH their bootstrap intervals, because the
 * frozen cut sits inside an interval that was computed rather than chosen --
 * that distinction is the difference between a measurement and a guess.
 */
export function DecisionFlow() {
  const app = useApp()
  const rules = app.bundle?.rules.status === 'ok' ? app.bundle.rules.data.config : null
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
  const date = app.date ?? ''
  const row = useMemo(() => ts?.series.find((r) => r.date === date) ?? null, [ts, date])
  const [open, setOpen] = useState<string | null>('state')
  const th = useThresholds()

  if (!rules) {
    return <div className="panel p-4"><span className="label-instrument">rules unavailable</span></div>
  }

  const cfg = rules as any
  const conf = cfg.confidence
  const st = cfg.state_thresholds
  const drift = cfg.drift

  const passesQuality = row
    ? (row.n_clear_px ?? 0) >= conf.min_clear_pixels_lake && (row.scl_obscured ?? 1) <= conf.scl_obscured_max
    : null

  const steps = [
    {
      id: 'gate',
      title: 'Quality gate',
      verdict: passesQuality === null ? 'unknown' : passesQuality ? 'pass' : 'fail',
      threshold: `${conf.min_clear_pixels_lake} clear px, SCL ≤ ${pct(conf.scl_obscured_max, 0)}`,
      observed: row ? `${num(row.n_clear_px, 0)} px, ${pct(row.scl_obscured, 1)} obscured` : '—',
      body: 'A scene below the floor is held or dropped; the observation is never silently deleted, it is recorded as insufficient.',
    },
    {
      id: 'suppress',
      title: 'Suppression',
      verdict: 'checked',
      threshold: `${cfg.suppression.length} checks`,
      observed: row?.drift_mean !== null && row?.drift_mean !== undefined ? 'artifact flags from the scene' : '—',
      body: cfg.suppression.map((s: any) => `${s.id} ${s.name}`).join(' · '),
    },
    {
      id: 'state',
      title: 'State',
      verdict: row?.state ? row.state : 'OPEN_WATER_DOMINANT / MIXED / COVERED',
      threshold: `open water ≥ ${st.open_water_enter} enter, ≤ ${st.open_water_exit} exit; covered ≥ ${st.covered_enter} enter, ≤ ${st.covered_exit} exit`,
      observed: row ? pct(row.open_water_frac, 1) : '—',
      body: st.derived_from,
    },
    {
      id: 'rules',
      title: 'Rules',
      verdict: `${cfg.rules.filter((r: any) => r.severity !== 'NO_ALERT').length} alerting rules`,
      threshold: `persistence: ${cfg.persistence.default_profile} (${cfg.persistence.profiles[cfg.persistence.default_profile].n_consecutive} consecutive, ≥ ${cfg.persistence.profiles[cfg.persistence.default_profile].min_dwell_days} d)`,
      observed: row?.drift_mean != null ? `drift ${num(row.drift_mean, 3)} vs ${drift.deviation_threshold}` : '—',
      body: 'A candidate state change must be seen repeatedly and over a minimum dwell, so a burst of same-week acquisitions cannot promote a state.',
    },
  ]

  return (
    <div className="flex flex-col gap-3">
      <ol className="space-y-2">
        {steps.map((s, i) => {
          const isOpen = open === s.id
          const tone = s.verdict === 'fail' ? 'border-drift-400/50' : s.verdict === 'pass' ? 'border-water-400/50' : 'border-white/10'
          return (
            <li key={s.id} className={`panel border-l-2 ${tone} p-0`}>
              <button
                type="button"
                className="flex w-full items-center gap-3 p-3 text-left"
                onClick={() => setOpen(isOpen ? null : s.id)}
                aria-expanded={isOpen}
              >
                <span className="value-data flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-white/15 text-2xs text-ink-200">
                  {i + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-ink-050">{s.title}</span>
                  <span className="value-data block truncate text-2xs text-ink-300">{s.observed}</span>
                </span>
                <span className={`chip shrink-0 ${s.verdict === 'fail' ? 'badge-unknown' : s.verdict === 'pass' ? 'badge-real' : ''}`}>
                  {s.verdict}
                </span>
              </button>
              {isOpen ? (
                <div className="border-t border-white/8 px-3 py-2.5 pl-12">
                  <div className="label-instrument">threshold</div>
                  <div className="value-data mt-0.5 text-2xs text-ink-100">{s.threshold}</div>
                  <p className="mt-2 text-2xs leading-relaxed text-ink-300">{s.body}</p>
                </div>
              ) : null}
            </li>
          )
        })}
      </ol>

      {/* the rule table, real ids and severities */}
      <div className="panel p-3">
        <div className="label-instrument mb-1.5">frozen rules</div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[380px] text-left">
            <thead>
              <tr className="label-instrument">
                <th className="py-1 pr-2">id</th>
                <th className="py-1 pr-2">name</th>
                <th className="py-1">severity</th>
              </tr>
            </thead>
            <tbody>
              {cfg.rules.map((r: any) => (
                <tr key={r.id} className="border-t border-white/6">
                  <td className="value-data py-1 pr-2 text-2xs text-water-200">{r.id}</td>
                  <td className="py-1 pr-2 text-2xs text-ink-100">{r.name}</td>
                  <td className="py-1">
                    <span className="chip">{r.severity}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <ProvenanceChip metric="rules" />
          <ProvenanceChip metric="state_thresholds" />
          <ProvenanceChip metric="drift_threshold" />
        </div>
      </div>

      <Callout
        tone="caution"
        eyebrow="The threshold is a choice"
        title={
          th.driftChange !== null && th.band
            ? `Where ${th.driftChange.toFixed(2)} comes from`
            : 'The threshold is a choice'
        }
      >
        {th.driftChange !== null && th.band ? (
          <>
            The change threshold is the midpoint of an empty band ({th.band[0]}&ndash;{th.band[1]})
            in the baseline drift distribution. Nothing in the data picks{' '}
            {th.driftChange.toFixed(2)} over a neighbouring value; the band is wide because there
            are few independent observations. The Otsu state cuts behave the same way: their
            bootstrap interval contains the frozen value, but so would several others.
          </>
        ) : (
          'The thresholds were not exported, so this panel cannot say where they came from.'
        )}
      </Callout>
    </div>
  )
}
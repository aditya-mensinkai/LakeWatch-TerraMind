import { useMemo, useState } from 'react'
import { useApp } from '../state/AppState'
import { AlertCard } from '../components/AlertCard'
import { Badge } from '../components/Badge'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { SEVERITY_COLOR } from '../lib/color'
import { dateLong } from '../lib/format'

type Row = {
  key: string
  rule: string
  date: string
  severity: string
  status: string
  reason: string
  suppressed: boolean
  raised: boolean
}

/**
 * 4h: the alerts list.
 *
 * Not just the alerts that fired. It also lists the SUPPRESSED and PENDING rows
 * and the gaps that should have raised a NO_DATA alert but did not (the Phase 10
 * defect). A list that only shows what fired would overstate the system's
 * coverage, which is precisely the failure this project is trying not to repeat.
 */
export function AlertsList() {
  const app = useApp()
  const alerts = app.bundle?.alerts.status === 'ok' ? app.bundle.alerts.data : null
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState<'all' | 'fired' | 'not'>('all')

  const rows = useMemo<Row[]>(() => {
    if (!alerts) return []
    const out: Row[] = []
    for (const s of alerts.samples) {
      out.push({
        key: `s-${s.alert_id}`,
        rule: s.rules_fired?.[0] ?? (s.kind === 'NO_DATA' ? 'R-30' : 'R-01'),
        date: s.date, severity: s.severity, status: s.status,
        reason: s.why, suppressed: s.status === 'SUPPRESSED', raised: s.severity !== 'NO_ALERT',
      })
    }
    const hr = alerts.heldout_replay as any
    for (const [i, a] of (hr?.alerts ?? []).entries()) {
      out.push({
        key: `h-${i}`, rule: a.rule_id, date: a.date, severity: a.severity,
        status: a.status ?? 'NEW', reason: a.message,
        suppressed: (a.suppressed_by?.length ?? 0) > 0, raised: true,
      })
    }
    for (const [i, g] of (alerts.heldout_replay?.gaps ?? []).entries()) {
      // gaps live on the timeseries export; shown here from the same source
      void g; void i
    }
    // the conformance gaps, from the timeseries alert markers
    const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
    for (const [i, a] of (ts?.alerts ?? []).entries()) {
      if (a.raised !== false) continue
      out.push({
        key: `g-${i}`, rule: a.rule_id, date: a.date, severity: a.severity,
        status: 'NOT RAISED', reason: a.message, suppressed: false, raised: false,
      })
    }
    return out.sort((a, b) => (a.date < b.date ? 1 : -1))
  }, [alerts, app.bundle])

  if (!alerts) return <div className="panel p-4"><span className="label-instrument">alerts unavailable</span></div>

  const shown = rows.filter((r) => filter === 'all' || (filter === 'fired' ? r.raised : !r.raised))

  return (
    <div className="panel p-3" data-alerts-list>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="label-instrument">alerts, suppressions and silences</div>
          <div className="text-2xs text-ink-300">
            {rows.filter((r) => r.raised).length} raised &middot;{' '}
            {rows.filter((r) => !r.raised).length} not raised
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <Badge kind="illustrative">Illustrative replay, not validation</Badge>
          <ProvenanceChip metric="alerts" />
        </div>
      </div>

      <div className="mt-2 flex items-center gap-1">
        {(['all', 'fired', 'not'] as const).map((f) => (
          <button key={f} type="button" onClick={() => setFilter(f)} aria-pressed={filter === f}
            className={`chip ${filter === f ? 'border-water-400/60 text-water-200' : ''}`}>
            {f === 'not' ? 'not raised' : f}
          </button>
        ))}
      </div>

      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[420px] text-left">
          <thead>
            <tr className="label-instrument">
              <th className="py-1 pr-2">rule</th>
              <th className="py-1 pr-2">date</th>
              <th className="py-1 pr-2">severity</th>
              <th className="py-1 pr-2">status</th>
              <th className="py-1">why</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key} className="border-t border-white/6 align-top">
                <td className="value-data py-1.5 pr-2 text-2xs text-water-200">{r.rule}</td>
                <td className="value-data py-1.5 pr-2 text-2xs text-ink-200 whitespace-nowrap">{r.date}</td>
                <td className="py-1.5 pr-2">
                  <span className="chip" style={{ color: SEVERITY_COLOR[r.severity], borderColor: SEVERITY_COLOR[r.severity] }}>
                    {r.severity}
                  </span>
                </td>
                <td className="py-1.5 pr-2">
                  <span className={`chip ${r.raised ? '' : 'badge-unknown'}`}>{r.status}</span>
                </td>
                <td className="py-1.5 text-2xs leading-snug text-ink-300">
                  {r.reason}
                  {r.key.startsWith('s-') ? (
                    <button type="button" onClick={() => setOpen(open === r.key ? null : r.key)}
                      className="ml-1 text-water-300 hover:underline">
                      {open === r.key ? 'hide' : 'detail'}
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {open ? (
        <div className="mt-2">
          {alerts.samples.filter((s) => `s-${s.alert_id}` === open).map((s) => (
            <AlertCard key={s.alert_id} sample={s} defaultOpen={false} />
          ))}
        </div>
      ) : null}

      <p className="mt-2 text-2xs leading-relaxed text-ink-400">
        Every row is a dry run. &ldquo;Not raised&rdquo; rows are the three held-out gaps over 45
        days that the frozen engine should have flagged as NO_DATA &mdash; the Phase 10 defect,
        now fixed and tested, but not yet validated forward in time.
        {' '}
        <span className="value-data">{rows.find((r) => r.status === 'NOT RAISED') ? dateLong(rows.find((r) => r.status === 'NOT RAISED')!.date) : ''}</span>
      </p>
    </div>
  )
}
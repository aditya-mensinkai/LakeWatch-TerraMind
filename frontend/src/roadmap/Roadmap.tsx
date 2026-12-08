import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { Panel, PanelGrid, PanelHeader, PanelBody } from '../components/Panel'
import { Badge } from '../components/Badge'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { Callout } from '../components/Callout'
import { DASH } from '../lib/format'

type Step = {
  key: string
  title: string
  status: 'done' | 'in progress' | 'blocked' | 'proposed'
  body: string
  need?: string
}

/**
 * Task 6: the closing section.
 *
 * Statuses are taken from the phase reports, not from optimism. Two of the
 * three next steps are blocked on a person, not on code, and the panel says so
 * plainly rather than listing them as "upcoming work".
 */
export function Roadmap() {
  const app = useApp()
  const limits = app.bundle?.limits.status === 'ok' ? app.bundle.limits.data : null
  const phases = app.bundle?.phase.status === 'ok' ? app.bundle.phase.data : null

  /* These three counts are quoted in prose below, so they are read from the
     exported files rather than typed in. If an export is missing the sentence
     degrades to a dash instead of printing a stale number. */
  const conformance = useMemo(() => {
    if (app.bundle?.tests.status !== 'ok') return null
    const s = app.bundle.tests.data.suites.find((x) => /conformance/i.test(x.name))
    if (!s) return null
    return { passed: s.passed, total: s.passed + s.failed }
  }, [app.bundle?.tests])

  const kit = app.bundle?.labels.status === 'ok' ? app.bundle.labels.data : null

  const cadenceDays = useMemo(() => {
    if (app.bundle?.ts.status !== 'ok') return null
    const v = app.bundle.ts.data.visibility as { days_per_usable_observation_over_declared_window?: number }
    return Number.isFinite(v?.days_per_usable_observation_over_declared_window)
      ? Math.round(v.days_per_usable_observation_over_declared_window as number)
      : null
  }, [app.bundle?.ts])

  const steps: Step[] = [
    {
      key: 'silence',
      title: 'Fix the silence rule',
      status: 'done',
      body: `Re-read the frozen rule, classified the Phase 10 failure as a conformance defect, and made the engine evaluate at every scheduled run date. ${
        conformance ? `${conformance.passed}/${conformance.total}` : '—'
      } conformance tests pass. The held-out window was not re-scored to judge the fix.`,
      need: 'The remaining work is forward validation, which needs time and a reviewer, not code.',
    },
    {
      key: 'labels',
      title: 'Label with annotators',
      status: 'blocked',
      body: `The labelling kit exists: ${kit ? kit.n_sampled : '—'} tokens, a schema, a guide and frozen splits. ${
        kit ? kit.n_human_labels_produced : '—'
      } human labels have been produced, so accuracy, precision, recall and lead time are all UNKNOWN.`,
      need: 'Annotators. The kit is ready; nobody has been asked.',
    },
    {
      key: 'shadow',
      title: 'Run a forward shadow period',
      status: 'blocked',
      body: 'Run the frozen rules on new scenes for a season and compare against nothing but the system’s own past behaviour. This is the only way to validate the silence fix.',
      need: 'A named shadow reviewer, a response window and an approved channel.',
    },
  ]

  const asks = [
    { who: 'Rules approver', why: 'To sign off on the frozen thresholds and any amendment.', status: 'UNFILLED' },
    { who: 'Internal shadow reviewer', why: 'To review alerts during the shadow period.', status: 'UNFILLED' },
    { who: 'Alert recipient', why: 'A warning with no recipient is a log line.', status: 'UNFILLED' },
    { who: 'Annotators', why: 'To produce the ground truth everything else waits on.', status: 'UNFILLED' },
    { who: 'Stakeholder for cadence', why: `To say whether a ~${cadenceDays ?? '—'}-day cadence is useful at all.`, status: 'UNASKED' },
  ]

  return (
    <div className="mx-auto max-w-[1200px] px-3 py-8 sm:px-6">
      <header className="mb-6">
        <div className="label-instrument">Roadmap and ask</div>
        <h1 className="mt-1 text-3xl text-ink-050">What would make this useful</h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-200">
          The engineering is in better shape than the programme. What is missing is people: a
          reviewer, a recipient, and annotators. Until those exist, the honest status is what the
          phase reports say it is.
        </p>
      </header>

      <PanelGrid cols={3} className="mb-4">
        {steps.map((s) => (
          <Panel key={s.key} className="p-4">
            <div className="flex items-start justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink-050">{s.title}</h3>
              <span className={`chip ${s.status === 'done' ? 'badge-real' : s.status === 'blocked' ? 'badge-unknown' : 'badge-schematic'}`}>
                {s.status}
              </span>
            </div>
            <p className="mt-2 text-2xs leading-relaxed text-ink-200">{s.body}</p>
            {s.need ? (
              <p className="mt-2 border-t border-white/8 pt-2 text-2xs leading-relaxed text-caution-300">
                {s.need}
              </p>
            ) : null}
          </Panel>
        ))}
      </PanelGrid>

      <PanelGrid cols={2}>
        <Panel className="p-4">
          <PanelHeader eyebrow="the ask" title="Roles and their status"
            right={
              <span className="flex flex-wrap gap-1.5">
                <ProvenanceChip metric="limits" />
                <ProvenanceChip metric="labels" label="labels" />
                <ProvenanceChip metric="cadence" label="cadence" />
              </span>
            } />
          <PanelBody>
            {/* On a phone the three columns cannot fit; the wrapper scrolls the table
                inside the panel instead of pushing the page sideways. */}
            <div className="-mx-1 overflow-x-auto px-1">
            <table className="w-full min-w-[340px] text-left">
              <thead><tr className="label-instrument"><th className="py-1 pr-2">role</th><th className="py-1 pr-2">why it matters</th><th className="py-1">status</th></tr></thead>
              <tbody>
                {asks.map((a) => (
                  <tr key={a.who} className="border-t border-white/6 align-top">
                    <td className="py-1.5 pr-2 text-2xs text-ink-100">{a.who}</td>
                    <td className="py-1.5 pr-2 text-2xs text-ink-300">{a.why}</td>
                    <td className="py-1.5"><span className="chip badge-unknown">{a.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
            <Callout tone="limit" className="mt-3" eyebrow="The blocker" title="A placeholder is not a name">
              The Phase 11 report records every governance role as unfilled. Approvals of the form
              &ldquo;[NAME]&rdquo; do not satisfy the requirement, so nothing that depends on a
              named human has moved.
            </Callout>
          </PanelBody>
        </Panel>

        <Panel className="p-4">
          <PanelHeader eyebrow="optional upgrade" title="Radar, to fill the cloud gaps"
            right={<Badge kind="schematic">proposal</Badge>} />
          <PanelBody>
            <p className="text-2xs leading-relaxed text-ink-200">
              The binding constraint is cloud: the lake is seen about once every three weeks. The
              original scope already named Sentinel-1 as a first-class input, and Phase 11
              promoted it from an audit item to a time-boxed feasibility spike. Radar sees through
              cloud, so it would address the actual problem rather than the symptom.
            </p>
            <ul className="mt-2 space-y-1 text-2xs text-ink-300">
              <li>&bull; <span className="text-ink-100">Status:</span> not started. A spike, not a commitment.</li>
              <li>&bull; <span className="text-ink-100">Risk:</span> radar and optical measure different things; a drift threshold calibrated on optical embeddings does not transfer.</li>
              <li>&bull; <span className="text-ink-100">What it would buy:</span> observations on cloudy days, which is most of them.</li>
            </ul>
            <Callout tone="caution" className="mt-3" eyebrow="Be honest here">
              This is the most attractive slide and the least tested claim. It is a proposal with
              no evidence behind it yet, and it is labelled as such.
            </Callout>
          </PanelBody>
        </Panel>
      </PanelGrid>

      <Panel className="mt-4 p-4">
        <PanelHeader eyebrow="status" title="Phase verdicts, verbatim" />
        <PanelBody>
          <div className="flex flex-wrap gap-1.5">
            {(phases?.phases ?? []).map((p, i) => (
              <span key={`${p.phase}-${i}`} className={`chip max-w-full whitespace-normal text-left leading-snug ${p.state === 'not_ready' ? 'badge-unknown' : p.state === 'stopped' ? 'badge-illustrative' : 'badge-real'}`}>
                P{p.phase}: {p.verdict}
              </span>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-2xs text-ink-300">Overall:</span>
            <span className="chip badge-illustrative">{limits?.verdict_phase11 ?? DASH}</span>
            <span className="text-2xs text-ink-400">Phase 10: {limits?.verdict_phase10 ?? DASH}</span>
          </div>
        </PanelBody>
      </Panel>

      <div className="mt-6 text-center">
        <button
          type="button"
          onClick={() => app.setView('story')}
          className="rounded-md border border-water-400/40 bg-water-400/10 px-4 py-2 text-sm text-water-200 hover:bg-water-400/20"
        >
          &larr; Back to the story
        </button>
      </div>
    </div>
  )
}
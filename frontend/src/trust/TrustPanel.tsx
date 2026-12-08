import { useMemo } from 'react'
import { useApp } from '../state/AppState'
import { Panel, PanelHeader, PanelBody, PanelGrid } from '../components/Panel'
import { Callout, MissingData } from '../components/Callout'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { VerifyButton } from './VerifyButton'
import { AvailabilityHeatmap } from '../story/visuals/AvailabilityHeatmap'
import { DASH, humanDays, int } from '../lib/format'

const STATE_TONE: Record<string, string> = {
  done: 'badge-real',
  hardened: 'badge-real',
  stopped: 'badge-illustrative',
  not_ready: 'badge-unknown',
}

/**
 * Task 5: the trust panel.
 *
 * Built to be confident, not apologetic: the honesty is the differentiator, so
 * it is presented as evidence rather than as a disclaimer. Every claim here
 * cites the file it rests on.
 */
export function TrustPanel() {
  const app = useApp()
  const limits = app.bundle?.limits.status === 'ok' ? app.bundle.limits.data : null
  const phases = app.bundle?.phase.status === 'ok' ? app.bundle.phase.data : null
  const frozen = app.bundle?.frozen.status === 'ok' ? app.bundle.frozen.data : null
  const tests = app.bundle?.tests.status === 'ok' ? app.bundle.tests.data : null
  const manifest = app.bundle?.manifest.status === 'ok' ? app.bundle.manifest.data : null
  const perf = app.bundle?.perf.status === 'ok' ? app.bundle.perf.data : null

  const gaps = useMemo(() => {
    const ds = app.dates.map((d) => Date.parse(d)).sort((a, b) => a - b)
    const out: number[] = []
    for (let i = 1; i < ds.length; i++) out.push(Math.round((ds[i]! - ds[i - 1]!) / 86_400_000))
    const hist = new Array(10).fill(0)
    for (const g of out) {
      const bucket = Math.min(9, Math.floor(g / 30))
      hist[bucket] += 1
    }
    return { gaps: out, hist, max: Math.max(...out, 0), median: [...out].sort((a, b) => a - b)[Math.floor(out.length / 2)] ?? 0 }
  }, [app.dates])

  const vis = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data.visibility : null

  return (
    <div className="mx-auto max-w-[1400px] px-3 py-6 sm:px-6">
      <header className="mb-6">
        <div className="label-instrument">Trust</div>
        <h1 className="mt-1 text-3xl text-ink-050">What is real, and what is not known</h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-200">
          This panel is the argument, not a disclaimer. The pipeline is reproducible, deterministic
          and hash-frozen; it has also never been validated against ground truth. Both statements
          are shown with their evidence, because a demo that hides the second one is not worth
          building.
        </p>
        {/* the scope statement, verbatim from the export. It is the sentence that
            separates this demo from a monitoring service, so it is shown, not
            paraphrased. */}
        {limits ? (
          <div className="mt-3 flex flex-wrap items-start gap-x-3 gap-y-1 border-l-2 border-drift-400/50 pl-3">
            <span className="label-instrument shrink-0 text-drift-300">
              {limits.mode.explanation}
            </span>
            <p className="min-w-0 max-w-3xl text-2xs leading-relaxed text-ink-200">
              {limits.mode.detail}
            </p>
            <ProvenanceChip metric="limits" />
          </div>
        ) : null}
      </header>

      <PanelGrid cols={2} className="mb-4">
        {/* a. phase ladder */}
        <Panel className="p-4">
          <PanelHeader eyebrow="a · phase ladder" title="Every phase, and its verdict"
            right={<ProvenanceChip metric="phase_status" />} />
          <PanelBody>
            <ol className="space-y-1.5">
              {(phases?.phases ?? []).map((p, i) => (
                <li key={`${p.phase}-${i}`} className="flex items-start gap-2">
                  <span className="value-data w-6 shrink-0 pt-0.5 text-2xs text-ink-400">P{p.phase}</span>
                  <span className={`chip mt-0.5 shrink-0 ${STATE_TONE[p.state] ?? ''}`}>{p.state.replace('_', ' ')}</span>
                  <span className="min-w-0">
                    <span className="block text-2xs leading-snug text-ink-100">{p.verdict}</span>
                    {p.detail ? <span className="block text-2xs leading-snug text-ink-400">{p.detail}</span> : null}
                  </span>
                </li>
              ))}
            </ol>
            <Callout tone="limit" className="mt-3" eyebrow="Phase 10" title="NOT READY">
              Two pre-registered silence criteria failed. A 257-day gap produced no alert while no
              usable scene existed. The rule was re-read, found to be time-driven, and the engine
              was fixed as a conformance defect &mdash; but the fix is tested, not yet validated
              forward in time.
            </Callout>
          </PanelBody>
        </Panel>

        {/* b. frozen artifacts */}
        <Panel className="p-4">
          <PanelHeader eyebrow="b · frozen artifacts" title="Hash-pinned, and verified here"
            right={<ProvenanceChip metric="frozen_hashes" />} />
          <PanelBody>
            <div className="max-h-56 overflow-auto">
              <table className="w-full text-left">
                <thead><tr className="label-instrument"><th className="py-1 pr-2">artifact</th><th className="py-1">sha-256</th></tr></thead>
                <tbody>
                  {(frozen?.entries ?? []).map((e) => (
                    <tr key={e.path} className="border-t border-white/6">
                      <td className="value-data py-1 pr-2 text-[9px] text-ink-200 break-all">{e.path}</td>
                      <td className="value-data py-1 text-[9px] text-ink-400" title={e.sha256}>{e.sha256.slice(0, 16)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-2xs leading-relaxed text-ink-400">
              These hashes describe files inside the repository, which a browser cannot reach. They
              are shown for audit, not re-verified here. The check below verifies the files this app
              actually loads.
            </p>
            <div className="mt-3 border-t border-white/8 pt-3">
              {manifest ? <VerifyButton files={manifest.files} /> : null}
            </div>
          </PanelBody>
        </Panel>

        {/* c. tests */}
        <Panel className="p-4">
          <PanelHeader eyebrow="c · tests" title="What the tests do and do not prove"
            right={<ProvenanceChip metric="tests" />} />
          <PanelBody>
            <div className="flex flex-wrap gap-3">
              <div>
                <div className="label-instrument">passed</div>
                <div className="value-data text-3xl text-veg-300">{tests ? int(tests.totals.passed) : DASH}</div>
              </div>
              <div>
                <div className="label-instrument">failed</div>
                <div className="value-data text-3xl text-ink-300">{tests ? int(tests.totals.failed) : DASH}</div>
              </div>
              <div>
                <div className="label-instrument">replay determinism</div>
                <div className="value-data text-3xl text-water-300">
                  {tests?.determinism.identical ? 'identical' : 'differs'}
                </div>
                <div className="text-2xs text-ink-400">{tests?.determinism.n_alerts ?? DASH} alerts</div>
              </div>
            </div>
            <div className="mt-3 space-y-1">
              {(tests?.suites ?? []).map((s) => (
                <div key={s.name} className="flex items-baseline justify-between gap-2 border-t border-white/6 pt-1">
                  <span className="text-2xs text-ink-200">{s.name}</span>
                  <span className="value-data text-2xs text-ink-300">{s.passed}/{s.passed + s.failed}</span>
                </div>
              ))}
            </div>
            <Callout tone="caution" className="mt-3" eyebrow="Read this" title="They are not accuracy">
              These are unit, conformance and determinism tests. Not one of them measures whether
              the system is right about the lake, because there is no ground truth to measure
              against. Passing 144 tests says the machinery behaves as specified &mdash; nothing
              about whether the specification finds real change.
            </Callout>
          </PanelBody>
        </Panel>

        {/* d. known / unknown */}
        <Panel className="p-4">
          <PanelHeader eyebrow="d · epistemic status" title="What we know, what we do not"
            right={<ProvenanceChip metric="what_we_know" />} />
          <PanelBody>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-md border border-veg-500/30 bg-veg-500/5 p-2.5">
                <div className="label-instrument text-veg-300">known</div>
                <ul className="mt-1.5 space-y-1.5">
                  {(limits?.what_we_know ?? []).map((k) => (
                    <li key={k} className="text-2xs leading-relaxed text-ink-200">&bull; {k}</li>
                  ))}
                </ul>
              </div>
              <div className="rounded-md border border-drift-400/30 bg-drift-400/5 p-2.5">
                <div className="label-instrument text-drift-300">unknown</div>
                <ul className="mt-1.5 space-y-1.5">
                  {(limits?.what_we_do_not_know ?? []).map((k) => (
                    <li key={k} className="text-2xs leading-relaxed text-ink-200">&bull; {k}</li>
                  ))}
                </ul>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(limits?.verdicts ?? []).map((v) => (
                <span key={v.id} className={`chip ${v.status === 'UNKNOWN' ? 'badge-unknown' : v.status === 'ASSUMED' ? 'badge-illustrative' : 'badge-real'}`}
                  title={`${v.claim}: ${v.value}${v.detail ? ` — ${v.detail}` : ''}`}>
                  {v.id} {v.status.toLowerCase()}
                </span>
              ))}
            </div>
          </PanelBody>
        </Panel>
      </PanelGrid>

      {/* e. cadence */}
      <Panel className="mb-4 p-4">
        <PanelHeader eyebrow="e · data cadence" title="How often the lake is actually seen"
          right={<ProvenanceChip metric="cadence" />} />
        <PanelBody>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1fr]">
            <div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div><div className="label-instrument">observations</div><div className="value-data text-2xl text-ink-050">{app.dates.length}</div></div>
                <div><div className="label-instrument">median gap</div><div className="value-data text-2xl text-ink-050">{humanDays(gaps.median)}</div></div>
                <div><div className="label-instrument">largest gap</div><div className="value-data text-2xl text-caution-300">{humanDays(gaps.max)}</div></div>
                <div><div className="label-instrument">days seen</div><div className="value-data text-2xl text-water-300">{vis ? `${((vis.share_days_without_observation_in_span as number) * 100).toFixed(1)}%` : DASH}<span className="text-2xs text-ink-400"> unseen</span></div></div>
              </div>
              <div className="mt-3">
                <div className="label-instrument mb-1">gap histogram (30-day buckets)</div>
                <svg viewBox="0 0 300 70" className="block w-full" style={{ height: 70 }} role="img" aria-label="Histogram of gaps between usable observations">
                  {gaps.hist.map((n, i) => {
                    const maxN = Math.max(...gaps.hist, 1)
                    const bw = 300 / gaps.hist.length
                    return (
                      <g key={i}>
                        <rect x={i * bw + 1} y={70 - (n / maxN) * 60} width={bw - 2} height={(n / maxN) * 60}
                          fill="var(--color-water-500)" fillOpacity={0.8} rx={1} />
                        <text x={i * bw + bw / 2} y={68} fontSize="5" fill="#5d7484" textAnchor="middle" fontFamily="var(--font-mono)">
                          {i * 30}
                        </text>
                      </g>
                    )
                  })}
                </svg>
              </div>
              <p className="mt-2 text-2xs leading-relaxed text-ink-300">
                In the held-out window, {vis ? int(vis.days_without_observation_in_span as number) : DASH} of{' '}
                {vis ? int(vis.span_days as number) : DASH} days carried no usable observation
                {vis ? ` (${((vis.share_days_without_observation_in_span as number) * 100).toFixed(1)}%)` : ''}.
                About one clear look every{' '}
                {vis ? (vis.days_per_usable_observation_over_declared_window as number).toFixed(0) : DASH}{' '}
                days across the declared window. A warning system that sees the lake fortnightly
                cannot promise to catch a change that lasts a week.
              </p>
            </div>
            <div>
              <AvailabilityHeatmap />
            </div>
          </div>
        </PanelBody>
      </Panel>

      {/* f. licensing */}
      <Panel className="p-4">
        <PanelHeader eyebrow="f · licensing and attribution" title="Sources, and the one that is unresolved"
          right={<ProvenanceChip metric="licensing" />} />
        <PanelBody>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <div className="text-2xs text-ink-200">
                <span className="label-instrument mb-0.5 block">imagery</span>
                Contains modified Copernicus Sentinel data 2017&ndash;2026. ESA/Copernicus, free and open.
              </div>
              <div className="text-2xs text-ink-200">
                <span className="label-instrument mb-0.5 block">model</span>
                {limits?.licensing?.terramind?.credit ?? 'IBM-ESA TerraMind 1.0 Base'}. Licence:{' '}
                <span className="text-drift-300">{limits?.licensing?.terramind?.licence ?? 'UNKNOWN'}</span>
              </div>
              <div className="text-2xs text-ink-200">
                <span className="label-instrument mb-0.5 block">outlines and water</span>
                Lake outlines &copy; OpenStreetMap contributors (ODbL). Permanent water &copy; JRC
                Global Surface Water (CC BY 4.0).
              </div>
            </div>
            <div>
              <MissingData
                what="Reference imagery is proprietary and is not shown"
                why="Esri World Imagery (Master License Agreement), Google and Microsoft imagery were used internally to design the labelling task. That licensing question is unresolved, and none of it appears anywhere in this application."
                source="phase6/LABELLING_GUIDE.md · phase7/PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md §A6"
              />
            </div>
          </div>
        </PanelBody>
      </Panel>

      {/* performance, stated as not measured */}
      <Panel className="mt-4 p-4">
        <PanelHeader eyebrow="g · pipeline performance" title="Timings: mostly not measured"
          right={<ProvenanceChip metric="perf" />} />
        <PanelBody>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(perf?.stages ?? []).map((s) => (
              <div key={s.stage} className="rounded-sm border border-white/8 p-2">
                <div className="label-instrument truncate">{s.stage}</div>
                <div className="value-data text-sm text-ink-200">{s.seconds === null ? 'not measured' : `${s.seconds}s`}</div>
              </div>
            ))}
          </div>
          <p className="mt-2 text-2xs text-ink-400">
            {perf?.note}
          </p>
        </PanelBody>
      </Panel>
    </div>
  )
}
import { useEffect, useMemo, useRef } from 'react'
import { useApp } from '../state/AppState'
import { STAGE_INDEX, type StageId } from './stages'
import { LazyMount } from '../components/LazyMount'
import { Badge } from '../components/Badge'
import { Callout } from '../components/Callout'
import { SceneImage } from '../components/SceneImage'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { AlertCard } from '../components/AlertCard'
import { TimeLapse } from './visuals/TimeLapse'
import { OrbitDiagram } from './visuals/OrbitDiagram'
import { QcPanel } from './visuals/QcPanel'
import { AvailabilityHeatmap } from './visuals/AvailabilityHeatmap'
import { HarmoniseCompare } from './visuals/HarmoniseCompare'
import { ChipGrid } from './visuals/ChipGrid'
import { ModelBlock } from './visuals/ModelBlock'
import { DriftPanel } from './visuals/DriftPanel'
import { DecisionFlow } from './visuals/DecisionFlow'

type Section = {
  id: string
  stage: StageId | null
  eyebrow: string
  title: string
  body: React.ReactNode
  visual: React.ReactNode
}

/**
 * Story mode: the three-minute explanation.
 *
 * A pinned visual column on desktop, stacked inline on a phone, with captions
 * scrolling past. An IntersectionObserver drives the pipeline spine in the
 * header so the viewer can always see which of the ten stages they are in.
 *
 * Every stage is built from a real exported value. The only schematic element
 * is the orbit diagram, and it says so on itself.
 */
export function StoryMode() {
  const app = useApp()
  const refs = useRef<Record<string, HTMLElement | null>>({})

  const scenes = app.bundle?.scenes.status === 'ok' ? app.bundle.scenes.data : null
  const alerts = app.bundle?.alerts.status === 'ok' ? app.bundle.alerts.data : null
  const limits = app.bundle?.limits.status === 'ok' ? app.bundle.limits.data : null
  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
  /* every number in the prose comes from a file: this is the availability block.
     Checked field by field, so a partial export falls back to an explicit
     "not exported" sentence instead of printing "undefined of undefined". */
  const vis = useMemo(() => {
    const v = ts?.visibility as
      | { span_days?: number; days_without_observation_in_span?: number; days_per_usable_observation_over_declared_window?: number }
      | undefined
    if (!v) return null
    if (!Number.isFinite(v.span_days) || !Number.isFinite(v.days_without_observation_in_span) || !Number.isFinite(v.days_per_usable_observation_over_declared_window)) return null
    return v as Required<NonNullable<typeof v>>
  }, [ts])

  const sampleAlert = useMemo(
    () => alerts?.samples.find((s) => s.kind === 'WATCH') ?? alerts?.samples[0] ?? null,
    [alerts],
  )
  const sampleRecovery = useMemo(
    () => alerts?.samples.find((s) => s.kind === 'RECOVERY') ?? null,
    [alerts],
  )

  const recentScenes = useMemo(() => {
    if (!scenes) return []
    return [...scenes.scenes]
      .filter((s) => s.has_chip)
      .sort((a, b) => (a.date < b.date ? 1 : -1))
      .slice(0, 6)
  }, [scenes])

  const sections: Section[] = [
    {
      id: 'S0', stage: 'satellite', eyebrow: 'S0 · Bellandur',
      title: 'Nine years of a lake, seen from orbit',
      body: (
        <>
          <p>
            Bellandur is a lake in south-east Bengaluru. Between 2017 and 2026 its surface
            flipped from mostly open water to mostly vegetation-like cover. This is the record as
            a satellite measured it, not as a campaign described it.
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            {[
              { h: 'Oxygen', p: 'A covered surface exchanges less oxygen with the air.' },
              { h: 'Storage', p: 'A lake full of plant matter holds less water.' },
              { h: 'Health', p: 'Dense surface growth is a nuisance where people live.' },
              { h: 'Detection', p: 'Clouds hide the lake for weeks at a time.' },
            ].map((c) => (
              <div key={c.h} className="panel p-2.5">
                <div className="label-instrument text-water-200">{c.h}</div>
                <p className="mt-1 text-2xs leading-relaxed text-ink-200">{c.p}</p>
              </div>
            ))}
          </div>
          <Callout tone="info" className="mt-3" eyebrow="Schematic">
            The four cards above are light schematic framing of <em>why</em> lake surface state
            matters. Every number and image in this demo, by contrast, is real.
          </Callout>
        </>
      ),
      visual: <TimeLapse />,
    },
    {
      id: 'S1', stage: 'search', eyebrow: 'S1 · Satellite and search',
      title: 'A pass every few days, when the sky allows',
      body: (
        <>
          <p>
            Sentinel-2 revisits on a fixed cycle. Each pass is a candidate scene; the pipeline
            searches an archive and lists what it finds by date.
          </p>
          <div className="mt-3 panel p-2.5">
            <div className="label-instrument mb-1.5">most recent usable scenes</div>
            <ul className="space-y-1">
              {recentScenes.map((s) => (
                <li key={s.scene_id} className="flex items-baseline justify-between gap-2">
                  <span className="value-data text-2xs text-ink-100">{s.date}</span>
                  <span className="text-2xs text-ink-300">{s.satellite}</span>
                  <span className="value-data text-2xs text-ink-300">
                    {s.tile_cloud_pct === null ? '—' : `${s.tile_cloud_pct.toFixed(0)}% cloud`}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <ProvenanceChip metric="availability" />
            <Badge kind="schematic">orbit diagram</Badge>
          </div>
        </>
      ),
      visual: <OrbitDiagram />,
    },
    {
      id: 'S2', stage: 'qc', eyebrow: 'S2 · Quality control',
      title: 'Most passes are thrown away',
      body: (
        <>
          <p>
            Every scene is measured over the lake polygon. Cloud and haze above a ceiling, or too
            few clear pixels, and the scene is rejected before any pixel is cut.
          </p>
          <p className="mt-2">
            {vis ? (
              <>
                In the held-out window,{' '}
                <span className="text-ink-050">
                  {vis.days_without_observation_in_span} of {vis.span_days} days
                </span>{' '}
                carried no usable observation &mdash; about one clear look every{' '}
                {Math.round(vis.days_per_usable_observation_over_declared_window)} days.
              </>
            ) : (
              <span className="text-ink-400">
                Availability figures are not exported, so this sentence cannot be shown.
              </span>
            )}
          </p>
          <div className="mt-3">
            <AvailabilityHeatmap />
          </div>
        </>
      ),
      visual: <QcPanel />,
    },
    {
      id: 'S3', stage: 'harmonise', eyebrow: 'S3 · Harmonisation',
      title: 'A processing change, corrected from the pixels',
      body: (
        <>
          <p>
            In early 2022 a processing-baseline change added a +1000 DN offset to a minority of
            scenes. The metadata contradicts itself, so the pipeline decides from the pixels: if
            even the darkest water reads as bright, the offset is present.
          </p>
        </>
      ),
      visual: <HarmoniseCompare />,
    },
    {
      id: 'S4', stage: 'chip', eyebrow: 'S4 · Chips and tokens',
      title: 'A fixed window, cut into 160 m cells',
      body: (
        <>
          <p>
            The search area is cut on a fixed grid &mdash; not fitted to the lake, so the same
            pixels are comparable across nine years. Each 224-pixel chip becomes 14&times;14
            tokens of 160 m.
          </p>
        </>
      ),
      visual: <ChipGrid />,
    },
    {
      id: 'S5', stage: 'embed', eyebrow: 'S5 · TerraMind',
      title: 'Each token becomes 768 numbers',
      body: (
        <>
          <p>
            A frozen foundation model, IBM-ESA TerraMind 1.0 Base, turns each 160 m token into a
            768-dimension vector. It is never trained on this lake; the embeddings are used as
            they arrive.
          </p>
        </>
      ),
      visual: <ModelBlock />,
    },
    {
      id: 'S6', stage: 'drift', eyebrow: 'S6 · Baseline and drift',
      title: 'How far each token has moved from normal',
      body: (
        <>
          <p>
            Each token is compared with a rolling bank of earlier scenes. The cosine distance is
            the drift. High drift means the surface is doing something the bank has not seen.
          </p>
        </>
      ),
      visual: <DriftPanel />,
    },
    {
      id: 'S7', stage: 'rules', eyebrow: 'S7 · State and rules',
      title: 'An observation becomes a decision',
      body: (
        <>
          <p>
            Alongside the embeddings, a simple index layer measures open water and
            vegetation-like cover directly. Frozen rules combine the two, with persistence and
            suppression, into a state and a severity.
          </p>
        </>
      ),
      visual: <DecisionFlow />,
    },
    {
      id: 'S8', stage: 'alert', eyebrow: 'S8 · Alert',
      title: 'What a warning would look like',
      body: (
        <>
          <p>
            An alert is assembled with its evidence: the headline, the numbers with intervals, the
            affected area, and a plain-language summary.
          </p>
          <Callout tone="caution" className="mt-3" eyebrow="Illustrative replay, not validation">
            These are dry-run payloads. Nothing was sent, and nothing here has been validated
            against ground truth.
          </Callout>
        </>
      ),
      visual: sampleAlert ? <AlertCard sample={sampleAlert} /> : <div className="panel p-4">No sample alert.</div>,
    },
    {
      id: 'S9', stage: null, eyebrow: 'S9 · Trust',
      title: 'What is real, and what is not known',
      body: (
        <>
          <p>
            The pipeline is reproducible, deterministic and hash-frozen. What it has <em>not</em>{' '}
            earned is accuracy: no ground truth exists, so precision, recall and lead time are
            unknown.
          </p>
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="panel p-2.5">
              <div className="label-instrument text-veg-300">we know</div>
              <ul className="mt-1 space-y-1 text-2xs text-ink-200">
                {(limits?.what_we_know ?? []).slice(0, 4).map((k) => (
                  <li key={k}>&bull; {k}</li>
                ))}
              </ul>
            </div>
            <div className="panel p-2.5">
              <div className="label-instrument text-drift-300">we do not know</div>
              <ul className="mt-1 space-y-1 text-2xs text-ink-200">
                {(limits?.what_we_do_not_know ?? []).slice(0, 4).map((k) => (
                  <li key={k}>&bull; {k}</li>
                ))}
              </ul>
            </div>
          </div>
          <button
            type="button"
            onClick={() => app.setView('trust')}
            className="mt-3 rounded-md border border-water-400/40 bg-water-400/10 px-3 py-1.5 text-xs text-water-200 hover:bg-water-400/20"
          >
            Open the full trust panel &rarr;
          </button>
        </>
      ),
      visual: sampleRecovery ? (
        <div className="flex flex-col gap-2">
          <SceneImage date={sampleRecovery.date} kind="false" />
          <AlertCard sample={sampleRecovery} defaultOpen={false} />
        </div>
      ) : (
        <div className="panel p-4"><span className="label-instrument">no recovery sample</span></div>
      ),
    },
    {
      id: 'S10', stage: null, eyebrow: 'S10 · The ask',
      title: 'What would make this useful',
      body: (
        <>
          <p>
            Three things, none of them code: someone to label, someone to review, and someone to
            receive. Until then the pipeline can explain a lake but cannot warn anyone about it.
          </p>
          <button
            type="button"
            onClick={() => app.setView('roadmap')}
            className="mt-3 rounded-md border border-white/12 px-3 py-1.5 text-xs text-ink-100 hover:border-water-400/50 hover:text-water-200"
          >
            Roadmap and ask &rarr;
          </button>
        </>
      ),
      visual: (
        <div className="grid gap-2">
          {[
            { n: '01', t: 'Fix the silence rule', s: 'Done in the engine, tested, not yet forward-validated.' },
            { n: '02', t: 'Label with annotators', s: 'The kit exists; no labels have been produced.' },
            { n: '03', t: 'Run a forward shadow period', s: 'Needs a named reviewer and a response window.' },
          ].map((c) => (
            <div key={c.n} className="panel flex items-start gap-3 p-3">
              <span className="value-data text-2xl text-water-300/50">{c.n}</span>
              <div>
                <div className="text-sm font-semibold text-ink-050">{c.t}</div>
                <div className="text-2xs text-ink-300">{c.s}</div>
              </div>
            </div>
          ))}
        </div>
      ),
    },
  ]

  /* the spine follows the section in view */
  useEffect(() => {
    if (!('IntersectionObserver' in window)) return
    const io = new IntersectionObserver((ents) => {
      const visible = ents
        .filter((e) => e.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0]
      if (!visible) return
      const id = (visible.target as HTMLElement).dataset.section
      const sec = sections.find((s) => s.id === id)
      if (sec?.stage) app.setStageIndex(STAGE_INDEX[sec.stage])
      else app.setStageIndex(-1)
    }, { rootMargin: '-45% 0px -45% 0px', threshold: [0, 0.2, 0.5] })
    for (const el of Object.values(refs.current)) if (el) io.observe(el)
    return () => io.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sections.length])

  return (
    <div className="mx-auto max-w-[1600px] px-3 sm:px-6">
      {sections.map((s, i) => (
        <section
          key={s.id}
          id={`section-${s.id}`}
          data-section={s.id}
          ref={(el) => { refs.current[s.id] = el }}
          className="grid scroll-mt-28 grid-cols-1 gap-5 py-10 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] lg:gap-10 lg:py-14"
          aria-labelledby={`h-${s.id}`}
        >
          {/* caption column */}
          <div className={`flex flex-col justify-center ${i % 2 === 1 ? 'lg:order-2' : ''}`}>
            <div className="label-instrument">{s.eyebrow}</div>
            <h2 id={`h-${s.id}`} className="mt-1.5 text-2xl text-ink-050 sm:text-3xl">
              {s.title}
            </h2>
            <div className="mt-3 max-w-prose text-sm leading-relaxed text-ink-200">
              {s.body}
            </div>
          </div>

          {/* visual column, pinned on desktop */}
          <div className={`${i % 2 === 1 ? 'lg:order-1' : ''}`} data-story-visual>
            <div className="lg:sticky lg:top-28">
              <LazyMount minHeight={360}>{s.visual}</LazyMount>
            </div>
          </div>
        </section>
      ))}

      <div className="border-t border-white/8 py-10 text-center">
        <p className="text-sm text-ink-200">
          That is the whole pipeline. Every step you just saw is built from a file in the
          repository.
        </p>
        <p className="mt-1 text-2xs text-ink-400">
          {ts ? `${ts.series.length} observations · ` : ''}
          {alerts ? `${alerts.samples.length} sample alerts · ` : ''}
          {scenes ? `${scenes.counts.total} scenes searched` : ''}
        </p>
      </div>
    </div>
  )
}
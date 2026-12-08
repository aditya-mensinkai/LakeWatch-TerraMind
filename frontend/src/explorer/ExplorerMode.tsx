import { useMemo, useState } from 'react'
import { useApp } from '../state/AppState'
import { Timeline, usePlayback, type AlertTick, type Window } from '../components/Timeline'
import { MapView, type MapLayer, type MapOverlay } from './MapView'
import { MetricsPanel } from './MetricsPanel'
import { TimeSeriesChart } from './TimeSeriesChart'
import { EmbeddingScatter } from './EmbeddingScatter'
import { CompareChart } from './CompareChart'
import { AlertsList } from './AlertsList'
import { TokenInspector } from '../components/TokenInspector'
import { LegendBar } from '../components/LegendBar'
import { RampLegend } from '../components/LegendBar'
import { LakeOverlayLegend } from '../components/LakeOverlay'
import { dateLong } from '../lib/format'
import { useCallback } from 'react'
import { useThresholds } from '../lib/thresholds'

const LAYERS: { id: MapLayer; label: string }[] = [
  { id: 'true', label: 'True colour' },
  { id: 'false', label: 'False colour' },
  { id: 'mask', label: 'Index mask' },
]

const OVERLAYS: { id: MapOverlay; label: string }[] = [
  { id: 'tokens', label: 'Token grid' },
  { id: 'drift', label: 'Drift heatmap' },
  { id: 'state', label: 'State' },
  { id: 'core', label: 'Water core' },
  { id: 'chips', label: 'Chip boundaries' },
  { id: 'zones', label: 'Inflow / outlet' },
]

/**
 * Explorer mode: the interactive dashboard.
 *
 * A local-only map, a scrubber over every usable observation, a metrics panel
 * with provenance, a linked time-series chart, a token inspector, an embedding
 * explorer, an honest comparison view and the full alerts list.
 *
 * On a phone the map keeps a usable aspect ratio, the two-column grids collapse
 * to one, and the scrubber stays reachable without horizontal scrolling.
 */
export function ExplorerMode() {
  const app = useApp()
  const [layer, setLayer] = useState<MapLayer>('true')
  const [overlays, setOverlays] = useState<Set<MapOverlay>>(new Set(['tokens', 'core']))
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  /* A token selection is either a scored token (which has drift) or a cell
     outside the 22-token scoring set, which is reported in place rather than
     silently ignored. */
  const [sel, setSel] = useState<{ tokIndex: number | null; row: number; col: number } | null>(null)
  const selectedToken = sel?.tokIndex ?? null
  const setSelectedToken = (t: number) => setSel({ tokIndex: t, row: Math.floor(t / 14), col: t % 14 })
  const th = useThresholds()

  usePlayback(app.dates.length, playing, speed, useCallback(() => app.advance(1), [app]))

  const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null

  /* The state overlay can only paint where a state was recorded, and the export
     records one for the held-out dates only. The legend states the coverage
     rather than letting the resting dates look like "state uncertain". */
  const stateCoverage = useMemo(() => {
    const tok = app.bundle?.tokens.status === 'ok' ? app.bundle.tokens.data : null
    const series = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data.series : null
    if (!tok || !series) return null
    /* Counted against the observations the scrubber moves through, so the
       denominator here is the same one the metrics panel and the chart use. */
    const dates = new Set(tok.dates)
    return {
      withState: Object.keys(tok.lake_state_by_date).filter((d) => dates.has(d)).length,
      total: series.length,
    }
  }, [app.bundle])

  const windows: Window[] = useMemo(() => {
    if (!ts) return []
    return [
      { start: ts.windows.baseline_fitting?.[0] ?? '', end: ts.windows.baseline_fitting?.[1] ?? '', label: 'baseline-fitting', color: 'rgba(53,214,234,0.10)' },
      { start: ts.windows.gap_scored_by_neither?.[0] ?? '', end: ts.windows.gap_scored_by_neither?.[1] ?? '', label: 'gap', color: 'rgba(255,255,255,0.05)' },
      { start: ts.windows.heldout?.[0] ?? '', end: ts.windows.heldout?.[1] ?? '', label: 'held-out', color: 'rgba(255,61,139,0.10)' },
    ].filter((w) => w.start && w.end)
  }, [ts])

  const alertTicks: AlertTick[] = useMemo(() => {
    if (!ts) return []
    return ts.alerts.map((a) => ({ date: a.date, severity: a.severity, rule_id: a.rule_id, raised: a.raised }))
  }, [ts])

  const toggle = (o: MapOverlay) => {
    setOverlays((prev) => {
      const next = new Set(prev)
      if (next.has(o)) next.delete(o)
      else next.add(o)
      return next
    })
  }

  return (
    <div className="mx-auto max-w-[1600px] px-3 py-4 sm:px-6">
      {/* scrubber */}
      <div className="panel p-3">
        <Timeline
          dates={app.dates} index={app.dateIndex} onChange={app.setDateIndex}
          windows={windows} alerts={alertTicks}
          playing={playing} onTogglePlay={() => setPlaying((v) => !v)}
          speed={speed} onSpeed={setSpeed} height={48} id="explorer"
        />
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        {/* map + controls.
            The map panel is capped at 68vh wide (see MapView) and centred, so
            the square Sentinel-2 envelope touches all four edges of its card
            instead of letterboxing inside a 4:3 one. The legend below is capped
            to the same width so the column reads as one stack. */}
        <div className="flex flex-col gap-2 lg:mx-auto lg:w-[min(100%,68vh)]">
          <div className="panel p-2">
            <div className="mb-2 flex flex-wrap items-center gap-1">
              <span className="label-instrument mr-1">layer</span>
              {LAYERS.map((l) => (
                <button key={l.id} type="button" onClick={() => setLayer(l.id)} aria-pressed={layer === l.id}
                  className={`chip ${layer === l.id ? 'border-water-400/60 text-water-200' : ''}`}>{l.label}</button>
              ))}
            </div>
            <div className="mb-2 flex flex-wrap items-center gap-1">
              <span className="label-instrument mr-1">overlay</span>
              {OVERLAYS.map((o) => (
                <button key={o.id} type="button" onClick={() => toggle(o.id)} aria-pressed={overlays.has(o.id)}
                  className={`chip ${overlays.has(o.id) ? 'border-water-400/60 text-water-200' : ''}`}>{o.label}</button>
              ))}
            </div>
            <MapView
              date={app.date ?? ''}
              layer={layer}
              overlays={overlays}
              onTokenClick={(s) => setSel(s)}
              className="aspect-square w-full"
            />
          </div>

          {overlays.has('drift') ? (
            <div className="panel p-2.5">
              <RampLegend title="cosine drift" min={0} max={0.7}
                thresholds={[
                  ...(th.driftElevated !== null ? [{ value: th.driftElevated, label: 'p95' }] : []),
                  ...(th.driftChange !== null
                    ? [{ value: th.driftChange, label: 'change', color: 'var(--color-drift-300)' }]
                    : []),
                ]} />
            </div>
          ) : overlays.has('state') ? (
            <div className="panel p-2.5">
              <LegendBar title="lake state" items={[
                { color: '#35d6ea', label: 'open water dominant' },
                { color: '#6faa29', label: 'mixed' },
                { color: '#3f6b18', label: 'cover' },
              ]} />
              {stateCoverage ? (
                <p className="mt-2 text-2xs leading-relaxed text-ink-300">
                  A state is recorded for{' '}
                  <span className="value-data text-ink-200">
                    {stateCoverage.withState} of {stateCoverage.total}
                  </span>{' '}
                  dates &mdash; the held-out window. On the other dates nothing is painted,
                  because no state was computed for them and an unrecorded state is not
                  the same as an uncertain one. The metrics panel derives a state for those
                  dates from the frozen thresholds, at lake level.
                </p>
              ) : null}
              <div className="mt-2"><LakeOverlayLegend /></div>
            </div>
          ) : (
            <div className="panel p-2.5">
              <LegendBar title="overlays" items={[
                { color: '#35d6ea', label: 'water core (JRC)' },
                { color: 'rgba(255,255,255,0.7)', label: 'lake outline (OSM)' },
                { color: '#f0a93b', label: 'inflow / outlet (provisional)' },
              ]} />
              <div className="mt-2"><LakeOverlayLegend zones={overlays.has('zones')} /></div>
            </div>
          )}
        </div>

        {/* metrics */}
        <div className="flex flex-col gap-2">
          <MetricsPanel />
          <TokenInspector
            tokIndex={selectedToken}
            unscored={sel && sel.tokIndex === null ? { row: sel.row, col: sel.col } : null}
            date={app.date ?? ''}
          />
          <div className="panel p-2.5">
            <div className="label-instrument mb-1.5">display</div>
            <label className="flex items-center gap-2 text-2xs text-ink-200">
              <input
                type="checkbox"
                checked={app.reduced}
                onChange={(e) => app.setMotionOverride(e.target.checked)}
                className="accent-water-400"
              />
              reduced motion {app.motionOverride === null ? '(following your system)' : '(overridden)'}
            </label>
            {app.motionOverride !== null ? (
              <button type="button" onClick={() => app.setMotionOverride(null)}
                className="mt-1 text-2xs text-water-300 hover:underline">
                follow system again
              </button>
            ) : null}
            <div className="mt-1 text-2xs text-ink-400">
              {app.date ? dateLong(app.date) : ''}
            </div>
          </div>
        </div>
      </div>

      {/* charts */}
      <div className="mt-3">
        <TimeSeriesChart />
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 xl:grid-cols-2">
        <EmbeddingScatter
          selectedToken={selectedToken}
          onSelectToken={(t) => { if (t !== null) setSelectedToken(t) }}
          onSelectDate={(d) => { const i = app.dates.indexOf(d); if (i >= 0) app.setDateIndex(i) }}
        />
        <CompareChart />
      </div>

      <div className="mt-3">
        <AlertsList />
      </div>
    </div>
  )
}
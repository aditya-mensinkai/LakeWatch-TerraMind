import { useMemo } from 'react'
import { useApp } from '../state/AppState'

/**
 * Thresholds the UI draws, read from the export instead of typed into a
 * component.
 *
 * These four numbers appear in axes, legends, callouts and the state label.
 * They used to be literals in five files, which meant a change to the frozen
 * rules would leave the UI confidently wrong. Now every one of them comes from
 * timeseries.json (which the export derives from phase5/FREEZE.json and
 * phase8/rules_config.json), and a missing export yields null so the caller can
 * say "not exported" rather than print a stale constant.
 */
export type Thresholds = {
  /** the declared change threshold, the midpoint of the empty band */
  driftChange: number | null
  /** the baseline p95 level, marked as "elevated" */
  driftElevated: number | null
  /** the empty band the midpoint was drawn from */
  band: [number, number] | null
  /** Otsu cut for OPEN_WATER_DOMINANT */
  stateOpen: number | null
  /** Otsu cut for MIXED */
  stateMixed: number | null
}

const numOrNull = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null

export function useThresholds(): Thresholds {
  const app = useApp()
  return useMemo(() => {
    const ts = app.bundle?.ts.status === 'ok' ? app.bundle.ts.data : null
    const rl = (ts?.reference_levels ?? {}) as Record<string, unknown>
    const st = (ts?.state_thresholds ?? {}) as Record<string, unknown>
    const rawBand = rl.empty_band
    const lo = Array.isArray(rawBand) ? numOrNull(rawBand[0]) : null
    const hi = Array.isArray(rawBand) ? numOrNull(rawBand[1]) : null
    return {
      driftChange: numOrNull(rl.drift_change) ?? numOrNull(ts?.drift_change_threshold),
      driftElevated: numOrNull(rl.drift_elevated),
      band: lo !== null && hi !== null ? [lo, hi] : null,
      stateOpen: numOrNull(st.state_cut_open_water),
      stateMixed: numOrNull(st.state_cut_mixed),
    }
  }, [app.bundle?.ts])
}

/** "0.302-0.491", or null when the band was not exported. */
export function bandText(t: Thresholds): string | null {
  return t.band ? `${t.band[0]}–${t.band[1]}` : null
}
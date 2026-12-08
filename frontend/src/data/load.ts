/**
 * Loading and validation of the exported data files.
 *
 * Two loading paths, in order:
 *   1. fetch('data/<file>')  -- the normal case, served by any static server
 *   2. the inline map        -- only present in the single-file build
 *
 * Path 2 exists because a zip unzipped onto a USB stick and opened with
 * file:// cannot fetch sibling files (browsers block it). In that build the
 * JSON is inlined at build time; the imagery stays external, and the UI says so
 * rather than rendering empty frames.
 *
 * Every file is validated with zod before use. A validation failure is a
 * first-class screen, not a console warning: if the export and the app have
 * drifted apart, the demo must say that instead of showing wrong numbers.
 */
import type { z } from 'zod'
import {
  Alerts, EmbeddingViz, FrozenManifest, ImageryIndex, Labels, Limits, Manifest,
  Perf, PhaseStatus, Provenance, Registry, Rules, Scenes, TestsSummary,
  Timeseries, Tokens,
} from './schemas'

export type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ok'; data: T; bytes: number; from: 'network' | 'inline' }
  | { status: 'error'; message: string }

/* The inline map is generated only in the single-file build (see vite.config.ts). */
let inlineMap: Record<string, unknown> | null | undefined   // undefined = not yet tried

async function getInline(): Promise<Record<string, unknown> | null> {
  if (inlineMap !== undefined) return inlineMap
  try {
    const mod = await import('virtual:inline-data')
    // a normal build ships this module carrying `null`, so this is the fallback
    // path only; a single-file build embeds the exported JSON here.
    inlineMap = (mod?.default ?? null) as Record<string, unknown> | null
  } catch {
    inlineMap = null
  }
  return inlineMap
}

const cache = new Map<string, unknown>()

export class DataError extends Error {
  file: string
  detail: string
  constructor(file: string, detail: string) {
    super(`${file}: ${detail}`)
    this.name = 'DataError'
    this.file = file
    this.detail = detail
  }
}

async function readRaw(rel: string): Promise<{ raw: unknown; from: 'network' | 'inline' }> {
  if (cache.has(rel)) return { raw: cache.get(rel), from: 'network' }
  // 0. from file:// the fetch API refuses every scheme but http(s), so the
  //    attempt can only produce a console error. Skip straight to the inline map
  //    that the single-file build embeds.
  const fileProtocol = typeof location !== 'undefined' && location.protocol === 'file:'
  // 1. try the filesystem next to the page
  if (!fileProtocol) {
    try {
      const res = await fetch(`data/${rel}`, { cache: 'no-cache' })
      if (res.ok) {
        const raw = await res.json()
        cache.set(rel, raw)
        return { raw, from: 'network' }
      }
    } catch {
      /* fall through to the inline map */
    }
  }
  // 2. the inline map
  const inline = await getInline()
  if (inline && rel in inline) {
    cache.set(rel, inline[rel])
    return { raw: inline[rel], from: 'inline' }
  }
  throw new DataError(
    rel,
    inline
      ? 'not present inline and not reachable next to the page'
      : 'could not be fetched. Run the export script, or serve the folder over http.',
  )
}

async function load<T>(rel: string, schema: z.ZodType<T>): Promise<LoadState<T>> {
  try {
    const { raw, from } = await readRaw(rel)
    const parsed = schema.safeParse(raw)
    if (!parsed.success) {
      const first = parsed.error.issues[0]
      throw new DataError(
        rel,
        `schema mismatch at ${first?.path.join('.') ?? '?'}: ${first?.message ?? 'unknown'}`,
      )
    }
    return {
      status: 'ok',
      data: parsed.data,
      bytes: JSON.stringify(raw).length,
      from,
    }
  } catch (e) {
    return {
      status: 'error',
      message: e instanceof Error ? e.message : String(e),
    }
  }
}

/* ---------------------------------------------------------------- individual */
export const loadManifest = () => load('manifest.json', Manifest)
export const loadScenes = () => load('scenes.json', Scenes)
export const loadRegistry = () => load('registry.geojson', Registry)
export const loadTokens = () => load('tokens.json', Tokens)
export const loadEmbeddingViz = () => load('embedding_viz.json', EmbeddingViz)
export const loadTimeseries = () => load('timeseries.json', Timeseries)
export const loadAlerts = () => load('alerts/index.json', Alerts)
export const loadRules = () => load('rules.json', Rules)
export const loadFrozenManifest = () => load('frozen_manifest.json', FrozenManifest)
export const loadTests = () => load('tests_summary.json', TestsSummary)
export const loadLimits = () => load('limits.json', Limits)
export const loadLabels = () => load('labels.json', Labels)
export const loadPhaseStatus = () => load('phase_status.json', PhaseStatus)
export const loadPerf = () => load('perf.json', Perf)
export const loadProvenance = () => load('provenance.json', Provenance)
export const loadImageryIndex = () => load('imagery/index.json', ImageryIndex)

/** Raw (unvalidated) access to a sub-file such as an alert payload. */
export async function loadRawJson<T = unknown>(rel: string): Promise<T> {
  const { raw } = await readRaw(rel)
  return raw as T
}

/** Loads the whole bundle. Any failure yields a partial bundle plus errors. */
export async function loadBundle() {
  const [manifest, scenes, registry, tokens, viz, ts, alerts, rules, frozen,
    tests, limits, labels, phase, perf, provenance, imagery] = await Promise.all([
    loadManifest(), loadScenes(), loadRegistry(), loadTokens(), loadEmbeddingViz(),
    loadTimeseries(), loadAlerts(), loadRules(), loadFrozenManifest(),
    loadTests(), loadLimits(), loadLabels(), loadPhaseStatus(), loadPerf(),
    loadProvenance(), loadImageryIndex(),
  ])
  const errors = [manifest, scenes, registry, tokens, viz, ts, alerts, rules,
    frozen, tests, limits, labels, phase, perf, provenance, imagery]
    .filter((s): s is Extract<typeof s, { status: 'error' }> => s.status === 'error')
    .map((s) => s.message)
  return {
    manifest, scenes, registry, tokens, viz, ts, alerts, rules, frozen,
    tests, limits, labels, phase, perf, provenance, imagery, errors,
  }
}

export type Bundle = Awaited<ReturnType<typeof loadBundle>>

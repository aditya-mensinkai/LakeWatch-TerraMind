/**
 * Zod schemas for every exported data file.
 *
 * The brief requires that every data file be validated at load. These schemas
 * are deliberately strict about the fields the UI renders and permissive about
 * the rest: the point is to fail loudly when the export changes underneath us,
 * not to re-implement the exporter.
 *
 * Every schema also carries the SOURCE ARTIFACT, so the provenance chip can
 * name a real file rather than a made-up one.
 */
import { z } from 'zod'

const num = z.number()
const numOrNull = z.number().nullable()
const strOrNull = z.string().nullable()

/* ------------------------------------------------------------------ manifest */
export const ManifestFile = z.object({
  path: z.string(),
  bytes: num,
  sha256: z.string().length(64),
  source: z.string(),
  note: z.string().optional().default(''),
})
export const Manifest = z.object({
  schema: z.literal('manifest/1'),
  generated_utc: z.string(),
  generator: z.string(),
  attribution: z.string(),
  total_bytes: num,
  n_files: num,
  files: z.array(ManifestFile),
})

/* -------------------------------------------------------------------- scenes */
export const SclFractions = z.object({
  water: numOrNull,
  vegetation: numOrNull,
  dark_area: numOrNull,
  cloud_low: numOrNull,
  cloud_med: numOrNull,
  cloud_hi: numOrNull,
  shadow: numOrNull,
  cirrus: numOrNull,
  snow: numOrNull,
  nodata: numOrNull,
})
export const Scene = z.object({
  scene_id: z.string(),
  date: z.string(),
  datetime_utc: strOrNull,
  satellite: strOrNull,
  relative_orbit: numOrNull,
  processing_baseline: numOrNull,
  boa_offset_applied: z.boolean(),
  tile_cloud_pct: numOrNull,
  sun_elevation: numOrNull,
  sun_azimuth: numOrNull,
  season: z.string(),
  season_year: z.string(),
  qc_status: z.string(),
  qc_reason: z.string(),
  glint_flag: z.boolean(),
  lake_clear_fraction: numOrNull,
  scl_obscured: numOrNull,
  scl_fractions: SclFractions,
  regime: z.string(),
  heldout: z.boolean(),
  has_chip: z.boolean(),
  lakes_chipped: z.array(z.string()),
})
export const Scenes = z.object({
  schema: z.literal('scenes/1'),
  source: z.string(),
  note: z.string(),
  attribution: z.string(),
  counts: z.object({ total: num, by_qc: z.record(z.string(), num) }),
  scenes: z.array(Scene),
})

/* ------------------------------------------------------------------ registry */
export const UtmTransform = z.object({
  source_crs: z.string(),
  target_crs: z.string(),
  origin_x_m: num,
  origin_y_m: num,
  origin_lon: num,
  origin_lat: num,
  pixel_size_m: num,
  chip_px: num,
  token_px: num,
  grid: z.string(),
  note: z.string(),
})
export const RegistryFeature = z.object({
  type: z.literal('Feature'),
  geometry: z.any(),
  properties: z.record(z.string(), z.any()),
})
export const Registry = z.object({
  type: z.literal('FeatureCollection'),
  schema: z.literal('registry/1'),
  source: z.string(),
  crs: z.string(),
  utm_transform: UtmTransform,
  /** TL, TR, BR, BL in EPSG:4326, as MapLibre's image source expects */
  envelope_corners_4326: z.tuple([
    z.tuple([num, num]), z.tuple([num, num]),
    z.tuple([num, num]), z.tuple([num, num]),
  ]),
  scoring_set: z.object({
    rule: z.string(),
    n_tokens: num,
    chip: z.string(),
    token_indices: z.array(num),
  }),
  counts: z.record(z.string(), num),
  features: z.array(RegistryFeature),
})

/* -------------------------------------------------------------------- tokens */
export const Tokens = z.object({
  schema: z.literal('tokens/1'),
  source: z.array(z.string()),
  provenance_check: z.object({
    n_checked_fitting: num,
    max_abs_diff_fitting: numOrNull,
    n_checked_heldout: num,
    max_abs_diff_heldout: numOrNull,
    sources: z.array(z.string()),
    note: z.string(),
  }),
  drift_method: z.string(),
  encoding: z.object({
    shape: z.string(),
    n_dates: num,
    n_tokens: num,
    drift_u16: z.string(),
    mndwi_i16: z.string(),
    ndvi_i16: z.string(),
  }),
  dates: z.array(z.string()),
  token_indices: z.array(num),
  tokens: z.array(
    z.object({
      tok_index: num,
      cls: z.string(),
      water_class: z.string(),
      chip_id: z.string(),
      tok_row: num,
      tok_col: num,
      footprint_m: num,
    }),
  ),
  lake_state_by_date: z.record(z.string(), z.string()),
  drift_u16: z.array(num),
  mndwi_i16: z.array(num),
  ndvi_i16: z.array(num),
  nearest_baseline: z.object({
    k: num,
    encoding: z.string(),
    scene_indices: z.array(num),
    note: z.string(),
  }),
})

/* ------------------------------------------------------------- embedding viz */
export const EmbeddingPoint = z.object({
  x: num,
  y: num,
  z: num,
  date: z.string(),
  token_index: num,
  tok_row: num,
  tok_col: num,
  sub_zone: strOrNull,
  state: strOrNull,
  drift: num,
})
export const EmbeddingViz = z.object({
  schema: z.literal('embedding_viz/1'),
  source: z.string(),
  model: z.string(),
  model_n_params: num,
  method: z.string(),
  pca_fit_set: z.string(),
  explained_variance_ratio: z.array(num),
  explained_variance_total: num,
  n_points_cap: num,
  subsampling: z.string(),
  mosaic: z.object({
    encoding: z.string(),
    token_order: z.array(z.string()),
    dates: z.array(z.string()),
    rgb_percentiles: z.array(num),
    note: z.string(),
  }),
  mosaic_rgb_b64: z.string(),
  scatter: z.object({ n_points: num, points: z.array(EmbeddingPoint) }),
  sample_vectors: z.array(
    z.object({
      date: z.string(),
      chip_id: z.string(),
      token_index: num,
      tok_row: num,
      tok_col: num,
      dim: num,
      l2_norm: num,
      values: z.array(num),
    }),
  ),
})

/* ---------------------------------------------------------------- timeseries */
export const SeriesRow = z.object({
  date: z.string(),
  window: z.enum(['baseline_fitting', 'heldout']),
  open_water_frac: numOrNull,
  vegetation_like_frac: numOrNull,
  ci_lo: numOrNull,
  ci_hi: numOrNull,
  ci_method: z.string(),
  drift_mean: numOrNull,
  drift_p90: numOrNull,
  scl_obscured: numOrNull,
  season: z.string(),
  satellite: strOrNull,
  processing_baseline: numOrNull,
  n_clear_px: numOrNull,
  n_blocks: numOrNull,
  art_bright_risk: z.boolean().nullable(),
  art_turbid_risk: z.boolean().nullable(),
  state: strOrNull,
  bank_n: numOrNull.optional(),
})
export const AlertMarker = z.object({
  rule_id: z.string(),
  severity: z.string(),
  date: z.string(),
  message: z.string(),
  window: z.string(),
  raised: z.boolean().optional(),
  note: z.string().optional(),
  source: z.string(),
})
export const Timeseries = z.object({
  schema: z.literal('timeseries/1'),
  source: z.array(z.string()),
  windows: z.record(z.string(), z.any()),
  regimes: z.record(z.string(), z.any()),
  changepoints: z.any(),
  reference_levels: z.any(),
  state_thresholds: z.any(),
  drift_change_threshold: num,
  drift_threshold_uncertainty: z.array(num),
  drift_threshold_note: z.string(),
  series: z.array(SeriesRow),
  alerts: z.array(AlertMarker),
  visibility: z.record(z.string(), z.any()),
  conformance_replay: z.any(),
  warnings: z.array(z.string()),
})

/* -------------------------------------------------------------------- alerts */
export const AlertSample = z.object({
  alert_id: z.string(),
  kind: z.string(),
  date: z.string(),
  severity: z.string(),
  status: z.string(),
  why: z.string(),
  summary: z.string(),
  confidence: strOrNull.optional(),
  illustrative: z.boolean(),
  illustrative_label: z.string(),
  source: z.string(),
  payload: z.string().optional(),
  rules_fired: z.array(z.string()).optional(),
  quicklook: z.record(z.string(), z.string()).optional(),
  geometry: z.record(z.string(), z.string()).optional(),
})
export const Alerts = z.object({
  schema: z.literal('alerts/1'),
  illustrative: z.boolean(),
  label: z.string(),
  source: z.array(z.string()),
  note: z.string(),
  history: z.array(z.record(z.string(), z.any())),
  heldout_replay: z.any(),
  samples: z.array(AlertSample),
})

/* --------------------------------------------------------------------- rules */
export const Rules = z.object({
  schema: z.literal('rules/1'),
  source: z.string(),
  frozen: z.object({ version: z.string(), sha256: z.string(), document: z.string() }),
  note: z.string(),
  config: z.any(),
})

export const FrozenManifest = z.object({
  schema: z.literal('frozen_manifest/1'),
  source: z.string(),
  note: z.string(),
  entries: z.array(
    z.object({
      path: z.string(),
      why: z.string(),
      sha256: z.string(),
      commit: z.string(),
      missing: z.boolean(),
    }),
  ),
})

export const TestsSummary = z.object({
  schema: z.literal('tests_summary/1'),
  run_utc: z.string(),
  note: z.string(),
  suites: z.array(
    z.object({
      name: z.string(),
      path: z.string(),
      passed: num,
      failed: num,
      detail: z.any().optional(),
    }),
  ),
  totals: z.object({ passed: num, failed: num }),
  determinism: z.object({ identical: z.boolean(), n_alerts: num, source: z.string() }),
  pytest_installed: z.boolean(),
})

/**
 * The labelling kit: a sample that HAS been built and a count of the human
 * labels that have NOT been produced. `n_human_labels_produced` is asserted to
 * be zero by the export, and the UI says so rather than implying the kit is
 * labelled.
 */
export const Labels = z.object({
  schema: z.literal('labels/1'),
  source: z.string(),
  note: z.string(),
  n_sampled: num,
  universe_lake_tokens: num,
  double_label_n: num,
  double_label_share: num,
  images_written: num,
  gap_limit_days: num,
  seed: num,
  version: z.string(),
  no_pseudolabel_in_kit: z.boolean(),
  design: z.record(z.string(), num),
  stratum_counts: z.record(z.string(), num),
  design_effect: z.record(z.string(), num),
  n_human_labels_produced: z.literal(0),
})

export const Limits = z.object({
  schema: z.literal('limits/1'),
  source: z.array(z.string()),
  verdict_phase10: z.string(),
  verdict_phase11: z.string(),
  mode: z.object({ explanation: z.string(), detail: z.string() }),
  verdicts: z.array(
    z.object({
      id: z.string(),
      claim: z.string(),
      value: z.string(),
      status: z.string(),
      detail: z.string().optional(),
      source: z.union([z.string(), z.array(z.string())]),
    }),
  ),
  what_we_know: z.array(z.string()),
  what_we_do_not_know: z.array(z.string()),
  licensing: z.any(),
})

export const PhaseStatus = z.object({
  schema: z.literal('phase_status/1'),
  source: z.string(),
  phases: z.array(
    z.object({
      phase: num,
      verdict: z.string(),
      state: z.string(),
      detail: z.string().optional(),
    }),
  ),
})

export const Perf = z.object({
  schema: z.literal('perf/1'),
  source: z.string(),
  note: z.string(),
  stages: z.array(
    z.object({
      stage: z.string(),
      seconds: numOrNull,
      status: z.string(),
      detail: z.string().optional(),
    }),
  ),
  batch_bench: z.any(),
})

export const Provenance = z.object({
  schema: z.literal('provenance/1'),
  note: z.string(),
  fields: z.array(
    z.object({ ui: z.string(), file: z.string(), field: z.string(), source_artifact: z.string() }),
  ),
})

export const ImageryIndex = z.object({
  schema: z.literal('imagery/1'),
  source: z.string(),
  attribution: z.string(),
  native_pixel_m: num,
  envelope_px: num,
  resample_factor: num,
  chips: z.record(z.string(), z.array(num)),
  absent_cell: z.string(),
  true_colour: z.string(),
  false_colour: z.string(),
  mask_encoding: z.object({
    kind: z.string(),
    NOT: z.string(),
    why: z.string(),
    classes: z.record(z.string(), z.string()),
    rule_source: z.string(),
  }),
  no_cloud_shadow_class: z.string(),
  dates: z.array(z.string()),
  files_per_date: z.array(z.string()),
  n_dates: num,
  total_bytes: num,
})

/* --------------------------------------------------------------- source map */
/** file -> the artifact the exported file was derived from. Used by the
 *  lineage test and by every provenance chip in the UI. */
export const DATA_SOURCES: Record<string, string> = {
  'manifest.json': 'frontend/scripts/export_demo_data.py',
  'scenes.json': 'phase3/data/scene_inventory_qc.csv',
  'registry.geojson': 'phase5/registry/lakewatch_v3.gpkg',
  'tokens.json': 'phase4/store/tokens_L5.npy (recomputed, verified vs phase8)',
  'embedding_viz.json': 'phase4/store/tokens_L5.npy',
  'timeseries.json': 'phase8/data/observations.csv + phase10/data/heldout_scenes.csv',
  'alerts/index.json': 'phase9/data/samples.json + phase9/out/lake/',
  'rules.json': 'phase8/rules_config.json',
  'limits.json': 'phase10/PHASE10_REPORT.md + phase11/PHASE11_REPORT.md',
  'phase_status.json': 'phase*/PHASE*_REPORT.md',
  'tests_summary.json': 'the seven test suites',
  'labels.json': 'phase6/data/kit_summary.json',
  'perf.json': 'phase4/data/batch_bench.json',
  'provenance.json': 'phase9/cited_outputs.json',
  'frozen_manifest.json': 'phase9/frozen_manifest.json',
}

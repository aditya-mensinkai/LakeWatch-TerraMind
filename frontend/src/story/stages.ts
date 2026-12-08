/**
 * The pipeline spine.
 *
 * These ten stages are the same spine rendered in the header and driven by the
 * story. Keeping one list means the header can never disagree with the story
 * about how many stages there are or what they are called.
 */
export type StageId =
  | 'satellite' | 'search' | 'qc' | 'harmonise' | 'chip'
  | 'embed' | 'drift' | 'state' | 'rules' | 'alert'

export type Stage = {
  id: StageId
  /** label in the header spine */
  label: string
  /** what actually happens, shown in the story caption */
  caption: string
  /** the story section that covers it */
  section: string
}

export const STAGES: Stage[] = [
  { id: 'satellite', label: 'Sentinel-2', section: 'S1', caption: 'Sentinel-2 revisits Bellandur every few days.' },
  { id: 'search', label: 'Search', section: 'S1', caption: 'Scenes are found and listed by date.' },
  { id: 'qc', label: 'Quality control', section: 'S2', caption: 'Cloud and haze are measured over the lake polygon.' },
  { id: 'harmonise', label: 'Harmonise', section: 'S3', caption: 'A processing change in 2022 is corrected for.' },
  { id: 'chip', label: 'Chip', section: 'S4', caption: 'A fixed 224-pixel window is cut into tokens.' },
  { id: 'embed', label: 'TerraMind', section: 'S5', caption: 'A frozen model turns each token into 768 numbers.' },
  { id: 'drift', label: 'Drift', section: 'S6', caption: 'Each token is compared with the baseline bank.' },
  { id: 'state', label: 'State', section: 'S7', caption: 'Water-like and vegetation-like cover are measured.' },
  { id: 'rules', label: 'Rules', section: 'S7', caption: 'Frozen rules turn observations into decisions.' },
  { id: 'alert', label: 'Alert', section: 'S8', caption: 'An alert is assembled, with its evidence.' },
]

export const STAGE_INDEX: Record<StageId, number> = STAGES.reduce(
  (acc, s, i) => ({ ...acc, [s.id]: i }),
  {} as Record<StageId, number>,
)

/** Story sections in order, so the header can show where the viewer is. */
export const SECTIONS = [
  'S0', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9', 'S10',
] as const
export type SectionId = (typeof SECTIONS)[number]

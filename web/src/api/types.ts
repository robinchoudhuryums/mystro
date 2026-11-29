export interface System {
  version: string
  data_root: string
  synced: boolean
  genres: string[]
  default_genre: string
  targets: { lufs: number; true_peak_dbtp: number }
}

export interface Session {
  id: string
  minutes: number
  calibrated: boolean
  minutes_since_break: number
  break_interval_min: number
  break_due: boolean
  spl_target_db: number
}

export interface Calibration {
  url: string
  level_dbfs: number
  seconds: number
}

export type JobState = 'queued' | 'running' | 'done' | 'failed'

export interface Job<Result = unknown> {
  id: string
  kind: string
  title: string
  created_at: string
  state: JobState
  stage: string
  fraction: number
  result: Result | null
  error: string | null
  finished_at: string | null
}

export interface InstallCheck {
  lufs: number
  true_peak_dbtp: number
  key: string | null
  tempo_bpm: number | null
  tools: Record<string, boolean>
}

export interface SectionView {
  label: string
  kind: string
  start_s: number
  end_s: number
  lufs: number
}

export interface BlindSaved {
  id: string
  winner: string
}

export interface ReferenceChoice {
  spec: string
  name: string
  is_default: boolean
  lufs: number
  /** "good", "ok" or "poor"; null when it was never checked. */
  quality: string | null
}

export interface GenreChoice {
  name: string
  references: ReferenceChoice[]
  /** The spec that asks for whichever reference sits closest to the mix. */
  closest: string
  has_curve: boolean
}

export interface MasterChoices {
  genres: GenreChoice[]
  default_genre: string | null
  prefer_closest: boolean
  targets: { lufs: number; true_peak_dbtp: number }
  chains: string[]
}

export interface RunRow {
  id: string
  title: string
  kind: string
  created_at: string
  genre: string | null
}

export interface LoudnessView {
  lufs: number
  true_peak_dbtp: number
  lra: number
  crest_db: number
}

export interface Finding {
  code: string
  severity: 'problem' | 'warn' | 'info'
  message: string
  at_s: number | null
  role: string
}

export interface ReferenceUsed {
  spec: string
  name: string
  /** True when MasterBench chose it as the closest in the genre. */
  picked: boolean
  why: string | null
  similarity: number | null
  others: { name: string; similarity: number }[]
}

export interface RunFile {
  name: string
  label: string
  url: string
}

export interface PlayerSource {
  id: string
  label: string
  url: string
  lufs: number
}

export interface RunView {
  id: string
  track: string
  title: string
  genre: string | null
  kind: string
  created_at: string
  duration_s: number
  key: string | null
  tempo_bpm: number | null
  target_lufs: number | null
  ceiling_dbtp: number | null
  loudness: { mix: LoudnessView; master?: LoudnessView; reference?: LoudnessView }
  limiter_db: number | null
  reference: ReferenceUsed | null
  sources: PlayerSource[]
  selected: string
  sections: SectionView[]
  findings: Finding[]
  files: RunFile[]
}

export interface RunStarted {
  run_id: string
}

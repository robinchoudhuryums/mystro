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

export interface RunHead {
  id: string
  track: string
  title: string
  genre: string | null
  kind: string
  created_at: string
}

export type SourceGroup = 'run' | 'master' | 'codec' | 'speaker' | 'stem'

export interface ComparedSource extends PlayerSource {
  group: SourceGroup
}

export interface OtherMaster {
  id: string
  created_at: string
  target_lufs: number | null
  lufs: number
}

export interface StreamingView {
  master_true_peak_dbtp: number
  codecs: { name: string; label: string; encoder: string; true_peak_dbtp: number; peak_change_db: number; lufs: number }[]
  skipped: string[]
  platforms: { platform: string; target_lufs: number; gain_db: number; result_lufs: number; message: string }[]
  flags: string[]
}

export interface ComparePage {
  run: RunHead
  sources: ComparedSource[]
  selected: string
  sections: SectionView[]
  has_master: boolean
  other_masters: OtherMaster[]
  has_stems: boolean
  streaming: StreamingView | null
  speakers: { name: string; label: string; message: string }[]
  speaker_notice: string
}

export interface FreshEarsDue {
  track: string
  title: string
  run_ids: string[]
  queued_at: string
}

export interface BandFigures {
  level_db: number | null
  against_reference_db: number | null
  against_curve_db: number | null
}

export interface BandView {
  name: string
  label: string
  low_hz: number
  high_hz: number
  mix: BandFigures
  master: BandFigures | null
  range: { median: number; p25: number; p75: number } | null
}

export interface StereoView {
  correlation: number
  side_mid_db: number
  low_mono_corr: number
  low_side_mid_db: number
  band_correlation: Record<string, number>
}

export interface BassNote {
  start_s: number
  end_s: number
  freq_hz: number
  note: string
  cents: number
  in_key: boolean | null
}

export interface LowEndView {
  source: string
  key: string | null
  notes: BassNote[]
  in_tune_share: number | null
  harmonic_hz: number | null
  harmonics_db: number | null
  clash: { hits: number; clashing: number; share: number; overlap_db: number; low_hz: number; high_hz: number } | null
}

export interface NotesIssue {
  title: string
  impact: string
  what: string
  evidence: string
  fix_in_mix: string
  fix_in_master: string
}

export interface NotesView {
  body: { summary: string; issues: NotesIssue[]; already_good: string[]; caveats: string[] }
  model: string
  served_by: string
  created_at: string
  cost_usd: number
  cached: boolean
  prompt_version: number
}

export interface NotesQuote {
  model: string
  input_tokens: number
  cost_usd: number
  spent_this_month_usd: number
  cap_usd: number
  over_cap: boolean
  key_status: string
  /** The exact JSON that would be sent. */
  payload: string
}

export interface AnalysisPage {
  run: RunHead
  spectrum: {
    freqs_hz: number[]
    levels_db: Record<string, number[]>
    curve: { freqs_hz: number[]; median_db: number[]; p25_db: number[]; p75_db: number[]; references: number } | null
  }
  bands: BandView[]
  band_threshold_db: number
  stereo: Record<string, StereoView>
  short_term_lufs: Record<string, number[]>
  duration_s: number
  key: string | null
  key_confidence: number | null
  key_by_hand: string | null
  tempo_bpm: number | null
  sections: SectionView[]
  sections_source: string | null
  hook_lift_lu: number | null
  markers: string
  low_end: LowEndView | null
  findings: Finding[]
  notes: NotesView | null
  notes_setup: { models: string[]; default_model: string; key_status: string }
}

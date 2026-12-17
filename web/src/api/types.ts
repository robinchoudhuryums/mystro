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

export type JobState = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'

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
  /** Asked to stop while running: it ends at its next stage. */
  stopping: boolean
}

export type CheckState = 'pass' | 'warning' | 'fail' | 'skipped'

/** One row of `masterbench doctor`: what was found, and what to do when that is not good news. */
export interface CheckRow {
  name: string
  label: string
  state: CheckState
  found: string
  fix: string
}

export interface InstallCheck {
  checks: CheckRow[]
  failed: boolean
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

export interface Unavailable {
  id: string
  label: string
  reason: string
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
  /** Versions the run has but the player cannot be given, and why. */
  unavailable: Unavailable[]
  selected: string
  sections: SectionView[]
  findings: Finding[]
  files: RunFile[]
}

export interface RunStarted {
  run_id: string
}

export interface ReferenceSuggestion {
  spec: string
  name: string
  why: string
  similarity: number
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
  unavailable: Unavailable[]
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
  /** Names that payload; the send carries it and is refused if the payload has changed. */
  payload_hash: string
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

export interface FlagView {
  code: string
  severity: 'problem' | 'warn' | 'info'
  message: string
  at_s: number | null
}

export interface StemSetView {
  name: string
  separated: boolean
  created_at: string
  stems: { name: string; role: string; url: string }[]
}

export interface DiagnosisView {
  set: string
  separated: boolean
  levels_db: Record<string, number>
  ratios: { key: string; label: string; value_db: number; reference_db: number | null }[]
  compared: boolean
  reconstruction_db: number | null
  flags: FlagView[]
  warning: string | null
}

export interface StemsPage {
  run: RunHead
  sets: StemSetView[]
  selected: string | null
  diagnosis: DiagnosisView | null
  models: { key: string; stems: string[] }[]
  default_model: string
  gain_limit_db: number
}

export interface VocalSourceView {
  id: string
  track: string
  title: string
  label: string
  kind: string
  created_at: string
}

export interface TuningSettingsView {
  key: string
  scale: string | null
  custom_notes: string[]
  retune_ms: number
  humanize: number
  amount: number
  preserve_formants: boolean
  formant_shift: number
  note_hold: boolean
  engine: string
}

export interface TuningPresetView {
  name: string
  description: string
  settings: TuningSettingsView
}

export interface VocalOverview {
  sources: VocalSourceView[]
  stems: { track: string; label: string }[]
  presets: TuningPresetView[]
  default_preset: string
  engines: string[]
  /** Scale kinds a vocal can be tuned to, besides the one its key implies. */
  scales: string[]
}

export interface NoteView {
  index: number
  start_s: number
  end_s: number
  /** Where it was sung, as a MIDI note number with a fraction. */
  center: number
  name: string
  /** Where tuning sends it. */
  target: number
  target_name: string
  cents: number
  in_key: boolean
  spread_cents: number
}

export interface PitchReportView {
  key: string
  key_source: string
  key_confidence: number | null
  scale: string
  scale_notes: string[]
  duration_s: number
  voiced_share: number
  notes: NoteView[]
  in_tune_share: number | null
  mean_cents: number | null
  mean_abs_cents: number | null
  out_of_key: number[]
  flags: FlagView[]
  curve_step_s: number
  curve: (number | null)[]
}

export interface NoteEditView {
  bypass: boolean
  target: number | null
}

export type NoteEdits = Record<string, NoteEditView>

export interface TunedView {
  id: string
  label: string
  created_at: string
  settings: TuningSettingsView
  notes: number
  corrected: number
  largest_cents: number
  before: Record<string, number | null>
  after: Record<string, number | null>
  lufs: number
  url: string
  preview_url: string | null
  flags: FlagView[]
}

export interface VocalPage {
  source: VocalSourceView
  report: PitchReportView | null
  edits: NoteEdits
  tuned: TunedView[]
  sources: PlayerSource[]
}

export interface BenchmarkRow {
  preset: string
  engine: string
  tuned_id: string
  seconds: number
  realtime_factor: number
  in_tune_share: number | null
  mean_abs_cents: number | null
  vibrato_kept: number | null
  timbre_change_db: number
}

export interface MixChoices {
  chains: { name: string; description: string }[]
  default_chain: string
  adlib_presets: string[]
  genres: string[]
  genre_targets_db: Record<string, number>
  default_target_db: number
  tuned: { id: string; label: string }[]
}

/** A vocal mix made earlier, found again on disk. */
export interface StoredMixView {
  id: string
  run_id: string | null
  title: string
  created_at: string | null
  mastered: boolean
  chain: string
  target_db: number
  final_ratio_db: number | null
  files: RunFile[]
}

export interface SectionRatio {
  label: string
  start_s: number
  end_s: number
  before_db: number | null
  after_db: number | null
  gain_db: number | null
  limited: boolean
}

export interface VocalMixView {
  id: string
  run_id: string
  mastered: boolean
  target_db: number
  target_source: string
  fader_db: number
  ride_range_db: [number, number]
  sections: SectionRatio[]
  final_ratio_db: number | null
  reference_ratio_db: number | null
  input_trim_db: number
  corrective_cuts: Record<string, number>[]
  deess: Record<string, number>
  carve: Record<string, number>
  tempo_bpm: number | null
  delay_ms: number | null
  trim_db: number
  preview_quality: boolean
  flags: FlagView[]
  files: RunFile[]
}

export interface BatchTrack {
  title: string
  run_id: string
  lufs_i: number
  loudness_offset_lu: number
  true_peak_dbtp: number
  lra: number
  loudest_section_lufs: number
  band_offsets_db: Record<string, number>
  reference: string | null
}

export interface BatchView {
  id: string
  name: string
  created_at: string
  run_ids: string[]
  /** How many tracks the set was to have; a set that was stopped has fewer. */
  asked: number
  stopped: boolean
  failures: { file: string; error: string }[]
  report: {
    tracks: BatchTrack[]
    loudness_spread_lu: number
    loudest_section_spread_lu: number
    max_true_peak_dbtp: number
    flags: { code: string; severity: string; message: string }[]
  } | null
}

export interface VersionsView {
  stem_set: string
  separated: boolean
  method: string
  sum_error_db: number
  versions: { name: string; file: string; lufs_i: number; true_peak_dbtp: number; limiter_reduction_db: number; url: string }[]
  flags: FlagView[]
}

export interface ReleasePage {
  run: RunHead
  checklist: { passed: boolean | null; text: string }[]
  files: RunFile[]
  versions: VersionsView | null
  /** Stem sets the versions can be made from, the one used by default first. */
  sets: { name: string; separated: boolean; source: string; created_at: string }[]
  has_stems: boolean
  has_master: boolean
}

export interface TrackPoint {
  slug: string
  title: string
  genre: string | null
  created_at: string
  run_id: string
  lufs_i: number
  true_peak_dbtp: number
  lra: number
  crest_db: number
  correlation: number | null
  band_deltas: Record<string, number>
  flags: string[]
  delta_vs: string | null
  hook_contrast_lu: number | null
  bass_in_tune_share: number | null
  vocal_in_tune_share: number | null
  vocal_mean_cents: number | null
}

export interface HabitView {
  code: string
  statement: string
  tracks: number
  considered: number
  mean_value: number | null
  confidence: number
  examples: string[]
  share: number
}

export interface TrendView {
  body: {
    summary: string
    habits: { title: string; evidence: string; why_it_matters: string; exercise: string; how_to_tell_it_worked: string }[]
    caveats: string[]
  }
  model: string
  served_by: string
  created_at: string
  cost_usd: number
  cached: boolean
}

export interface ProgressPage {
  tracks: TrackPoint[]
  considered: number
  habits: HabitView[]
  flags: { code: string; tracks: number; share: number }[]
  blind_tests: { created_at: string; title: string; winner: string; ranking: string[] }[]
  blind_wins: Record<string, number>
  trend: TrendView | null
  notes_setup: { models: string[]; default_model: string; key_status: string }
}

export interface LibraryReference {
  genre: string
  name: string
  spec: string
  is_default: boolean
  lufs: number
  true_peak_dbtp: number
  tempo_bpm: number | null
  key: string | null
  notes: string
  quality: string | null
  issues: string[]
  usable_for_curves: boolean
}

export interface LibraryPage {
  genres: { name: string; references: LibraryReference[]; curve: { references: number; created_at: string } | null }[]
  pick_closest: boolean
  chains: { name: string; summary: string }[]
  vocal_chains: string[]
  tuning_styles: string[]
  speakers: { name: string; label: string; description: string }[]
  speaker_notice: string
}

export interface SettingsView {
  data_root: string
  inbox: string
  index: string
  synced: boolean
  settings_file: string
  target_lufs: number
  ceiling_dbtp: number
  default_genre: string
  genres: string[]
  default_reference: 'default' | 'auto'
  watch_auto_master: boolean
  notes_model: string
  notes_models: string[]
  notes_monthly_cap_usd: number
  notes_spent_usd: number
  notes_key: string
  mcp_allow_writes: boolean
  mcp_allowed_dirs: string[]
  mcp_command: string
  break_interval_min: number
  spl_target_db: number
}

export type ChangeState = 'cleared' | 'better' | 'worse' | 'same' | 'new'

/** A run as one side of a comparison between bounces, or as one to pick. */
export interface Bounce {
  run_id: string
  created_at: string
  kind: string
  file: string
  same_file: boolean
}

export interface FindingChange {
  code: string
  state: ChangeState
  severity: Finding['severity']
  message: string
  /** What the finding said in the earlier bounce, when it got better or worse. */
  before: string | null
  at_s: number | null
  was: number | null
  now: number | null
}

export interface BandMove {
  band: string
  label: string
  before_db: number
  after_db: number
  moved: 'toward' | 'away' | 'same'
}

/** What a bounce did to the findings of the one before it. */
export interface ChangesView {
  run: Bounce
  /** Null when there was nothing to compare with; `reason` then says why. */
  against: Bounce | null
  reason: string | null
  findings: FindingChange[]
  bands: BandMove[]
  bands_against: string | null
  loudness: Partial<Record<'lufs_i' | 'true_peak_db' | 'lra' | 'crest_db', number>>
  band_levels_db: Record<string, number>
  sections_lu: Record<string, number>
  warnings: string[]
  counts: Record<ChangeState, number>
  headline: string | null
  /** The track's other runs, newest first, to compare with instead. */
  others: Bounce[]
}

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

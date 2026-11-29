import type { Session } from '../api/types'

export const SEGMENTS = 20

export interface Meter {
  clock: string
  lit: number
  caption: string
  level: string
}

/** What the session readout shows for a session. */
export function meter(session: Session): Meter {
  const minutes = Math.floor(session.minutes)
  const clock = `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
  const share = Math.min(session.minutes_since_break / session.break_interval_min, 1)
  const left = Math.max(1, Math.ceil(session.break_interval_min - session.minutes_since_break))
  return {
    clock,
    lit: session.break_due ? SEGMENTS : Math.floor(share * SEGMENTS),
    caption: session.break_due ? 'Break due' : `Break in ${left} min`,
    level: session.calibrated ? 'Calibrated' : 'Level not set',
  }
}

import { createContext, useContext } from 'react'
import type { Session } from '../api/types'

export interface SessionState {
  session: Session | null
  /** Why the last heartbeat failed, while it does: the server is not answering. */
  problem: string | null
  markCalibrated: () => Promise<void>
  tookBreak: () => Promise<void>
}

export const SessionContext = createContext<SessionState | null>(null)

export function useSession(): SessionState {
  const state = useContext(SessionContext)
  if (state === null) throw new Error('useSession needs a SessionProvider above it')
  return state
}

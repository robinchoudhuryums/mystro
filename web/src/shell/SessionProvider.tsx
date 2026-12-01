import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { api, message } from '../api/client'
import type { Session } from '../api/types'
import { SessionContext } from './sessionContext'

const HEARTBEAT_MS = 60_000

/** Keeps the listening session current: one heartbeat a minute while the app is open. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const beat = () =>
      api
        .post<Session>('/api/session/heartbeat')
        .then((next) => {
          if (!active) return
          setSession(next)
          setProblem(null)
        })
        .catch((reason: unknown) => {
          if (active) setProblem(message(reason))
        })
    void beat()
    const timer = setInterval(beat, HEARTBEAT_MS)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [])

  const markCalibrated = useCallback(
    () => api.post<Session>('/api/session/calibrated').then(setSession),
    [],
  )
  const tookBreak = useCallback(() => api.post<Session>('/api/session/break').then(setSession), [])

  return (
    <SessionContext.Provider value={{ session, problem, markCalibrated, tookBreak }}>
      {children}
    </SessionContext.Provider>
  )
}

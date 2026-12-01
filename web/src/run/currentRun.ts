import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, message } from '../api/client'
import type { RunRow } from '../api/types'

const KEY = 'masterbench.run'

/** Note which run was last opened, so other screens start on it. */
export function remember(runId: string): void {
  try {
    localStorage.setItem(KEY, runId)
  } catch {
    // Without storage each screen starts on the newest run instead.
  }
}

function remembered(): string | null {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

export interface CurrentRun {
  /** The run in the address, else the one last opened, else the newest; null if there are none. */
  runId: string | null
  recent: RunRow[]
  /** False until the list of runs has arrived. */
  ready: boolean
  /** Why the list of runs could not be read, if it could not. */
  error: string | null
  choose: (runId: string) => void
}

/** Which run a screen is about. Every screen shares it through the address and storage. */
export function useCurrentRun(): CurrentRun {
  const [params, setParams] = useSearchParams()
  const [recent, setRecent] = useState<RunRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const inAddress = params.get('run')

  useEffect(() => {
    let current = true
    api.get<RunRow[]>('/api/runs').then(
      (rows) => current && setRecent(rows),
      (reason: unknown) => {
        if (!current) return
        setRecent([])
        setError(message(reason))
      },
    )
    return () => {
      current = false
    }
  }, [])

  useEffect(() => {
    if (inAddress) remember(inAddress)
  }, [inAddress])

  const choose = useCallback((runId: string) => setParams({ run: runId }), [setParams])

  const known = new Set((recent ?? []).map((run) => run.id))
  const last = remembered()
  const fallback = last && known.has(last) ? last : (recent?.[0]?.id ?? null)
  return { runId: inAddress ?? fallback, recent: recent ?? [], ready: recent !== null, error, choose }
}

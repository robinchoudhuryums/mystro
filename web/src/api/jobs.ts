import { useCallback, useEffect, useRef, useState } from 'react'
import { api, message } from './client'
import type { Job } from './types'

type Source = Pick<EventSource, 'close' | 'onmessage' | 'onerror'>

export const finished = (job: Job) => job.state === 'done' || job.state === 'failed' || job.state === 'cancelled'

/**
 * Follow a job's event stream until it finishes. Returns a function that stops following.
 * `onLost` is called if the stream drops before the job has finished.
 */
export function followJob<R>(
  id: string,
  onChange: (job: Job<R>) => void,
  onLost: () => void,
  open: (url: string) => Source = (url) => new EventSource(url),
): () => void {
  const source = open(`/api/jobs/${id}/events`)
  source.onmessage = (event) => {
    const job = JSON.parse(event.data as string) as Job<R>
    if (finished(job)) source.close()
    onChange(job)
  }
  source.onerror = () => {
    source.close()
    onLost()
  }
  return () => source.close()
}

export interface JobHandle<R> {
  /** The job as last heard of. One that was cancelled ends with no result and no error. */
  job: Job<R> | null
  /** True from the click until the job has finished or was cancelled. */
  busy: boolean
  error: string | null
  start: (submit: () => Promise<Job<R>>) => void
}

/** Start one job at a time and keep its latest state. */
export function useJob<R>(): JobHandle<R> {
  const [job, setJob] = useState<Job<R> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const stop = useRef<(() => void) | null>(null)
  const gone = useRef(false)

  useEffect(() => {
    gone.current = false
    return () => {
      gone.current = true
      stop.current?.()
    }
  }, [])

  const start = useCallback((submit: () => Promise<Job<R>>) => {
    stop.current?.()
    setBusy(true)
    setError(null)
    setJob(null)

    const settle = (next: Job<R>) => {
      setJob(next)
      if (finished(next)) {
        setBusy(false)
        setError(next.error)
      }
    }
    const lost = () => {
      setBusy(false)
      setError('Lost contact with MasterBench before this finished.')
    }
    // A stream can drop while the job runs on. Ask once how the job stands: it may have
    // finished, or still be going, in which case it is followed again.
    const follow = (id: string, again: boolean) => {
      stop.current = followJob<R>(id, settle, () => {
        if (!again) return lost()
        api.get<Job<R>>(`/api/jobs/${id}`).then((now) => {
          if (gone.current) return
          settle(now)
          if (!finished(now)) follow(id, false)
        }, lost)
      })
    }

    submit()
      .then((queued) => {
        // The screen may have been left while the request was still uploading.
        if (gone.current) return
        setJob(queued)
        follow(queued.id, true)
      })
      .catch((reason: unknown) => {
        setBusy(false)
        setError(message(reason))
      })
  }, [])

  return { job, busy, error, start }
}

/**
 * Call `then` once for each result a job hands over. An effect written as
 * `if (result) then()` runs again whenever `then` is a new function, which for a callback
 * that refreshes its parent is every render: a loop.
 */
export function useResult<R>(result: R | null | undefined, then: (result: R) => void): void {
  const handled = useRef<R | null>(null)
  const latest = useRef(then)
  useEffect(() => {
    latest.current = then
  })
  useEffect(() => {
    if (result === null || result === undefined || handled.current === result) return
    handled.current = result
    latest.current(result)
  }, [result])
}

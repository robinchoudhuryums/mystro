import { useCallback, useEffect, useRef, useState } from 'react'
import { message } from './client'
import type { Job } from './types'

type Source = Pick<EventSource, 'close' | 'onmessage' | 'onerror'>

export const finished = (job: Job) => job.state === 'done' || job.state === 'failed'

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
  job: Job<R> | null
  /** True from the click until the job has finished. */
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

  useEffect(() => () => stop.current?.(), [])

  const start = useCallback((submit: () => Promise<Job<R>>) => {
    stop.current?.()
    setBusy(true)
    setError(null)
    setJob(null)
    submit()
      .then((queued) => {
        setJob(queued)
        stop.current = followJob<R>(
          queued.id,
          (next) => {
            setJob(next)
            if (finished(next)) {
              setBusy(false)
              setError(next.error)
            }
          },
          () => {
            setBusy(false)
            setError('Lost contact with MasterBench before this finished.')
          },
        )
      })
      .catch((reason: unknown) => {
        setBusy(false)
        setError(message(reason))
      })
  }, [])

  return { job, busy, error, start }
}

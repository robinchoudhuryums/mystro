import { useState } from 'react'
import { api, message } from '../api/client'
import type { Job } from '../api/types'
import { Button } from './Button'
import styles from './Progress.module.css'
import { Segments } from './Segments'

const COUNT = 40

interface Props {
  /** What `useJob` gave: the job as last heard of, and whether it is still going. */
  of: { job: Job | null; busy: boolean }
}

/**
 * A job from the click until it ends: its stage, how far along it is, and a way to stop it.
 * Shows nothing once the job is done or has failed, and says so when it was cancelled.
 */
export function Progress({ of: { job, busy } }: Props) {
  const [asked, setAsked] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  if (!busy) {
    if (job?.state !== 'cancelled') return null
    return (
      <p role="status" className="muted">
        {job.stage ? `Cancelled after “${job.stage}”. Nothing half-made is left; what was already whole is kept.` : 'Cancelled before it started.'}
      </p>
    )
  }

  const fraction = job?.fraction ?? 0
  const waiting = job?.state === 'queued'
  const stopping = job !== null && (job.stopping || asked === job.id)
  const stage = job === null ? 'Sending' : waiting ? 'Waiting for the job before it' : job.stage || 'Starting'
  const cancel = (id: string) => {
    setAsked(id)
    setProblem(null)
    api.post<Job>(`/api/jobs/${id}/cancel`).catch((reason: unknown) => {
      setAsked(null)
      setProblem(message(reason))
    })
  }
  return (
    <div className={styles.progress}>
      <div role="status" className={styles.status}>
        <div className={styles.row}>
          <span className="label">{stopping && !waiting ? `Stopping after: ${stage}` : stage}</span>
          <span className="label">{Math.round(fraction * 100)}%</span>
        </div>
        <Segments count={COUNT} lit={Math.round(fraction * COUNT)} tall />
      </div>
      {job !== null && (
        <div className={styles.row}>
          <span className="small muted">
            {stopping && !waiting && 'It stops when this stage is done, or finishes if this is the last one. Separating a song is a single stage.'}
          </span>
          <Button variant="quiet" disabled={stopping} onClick={() => cancel(job.id)}>
            Cancel
          </Button>
        </div>
      )}
      {problem && <p role="alert">Could not cancel: {problem}</p>}
    </div>
  )
}

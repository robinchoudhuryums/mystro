import type { Job } from '../api/types'
import styles from './Progress.module.css'
import { Segments } from './Segments'

const COUNT = 40

/** A running job's stage and how far along it is. */
export function Progress({ job }: { job: Job | null }) {
  const fraction = job?.fraction ?? 0
  const stage = job === null ? 'Sending' : job.state === 'queued' ? 'Waiting for the job before it' : job.stage || 'Starting'
  return (
    <div role="status" className={styles.progress}>
      <div className={styles.row}>
        <span className="label">{stage}</span>
        <span className="label">{Math.round(fraction * 100)}%</span>
      </div>
      <Segments count={COUNT} lit={Math.round(fraction * COUNT)} tall />
    </div>
  )
}

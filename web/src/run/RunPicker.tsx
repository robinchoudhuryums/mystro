import type { RunRow } from '../api/types'
import styles from './RunPicker.module.css'

interface Props {
  runId: string | null
  recent: RunRow[]
  onChoose: (runId: string) => void
}

function when(stamp: string): string {
  return new Date(stamp).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

/** Switch the screen to another run. */
export function RunPicker({ runId, recent, onChoose }: Props) {
  if (recent.length === 0) return null
  const listed = recent.some((run) => run.id === runId)
  return (
    <label className={styles.picker}>
      <span className="label">Run</span>
      <select value={runId ?? ''} onChange={(event) => onChoose(event.target.value)}>
        {!listed && runId && <option value={runId}>An older run</option>}
        {recent.map((run) => (
          <option key={run.id} value={run.id}>
            {run.title}, {run.kind === 'master' ? 'mastered' : 'analyzed'} {when(run.created_at)}
          </option>
        ))}
      </select>
    </label>
  )
}

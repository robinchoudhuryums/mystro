import { useState } from 'react'
import type { ReactNode } from 'react'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { Job, NotesQuote } from '../api/types'
import styles from '../analyze/MixNotes.module.css'
import { Button } from './Button'
import { Progress } from './Progress'

interface Props<Written> {
  /** Routes for the preview and for sending; both take the same request body. */
  previewUrl: string
  sendUrl: string
  request: Record<string, unknown>
  /** Called when the request changes, so a stale preview is not left on screen. */
  stale: unknown
  children: (written: Written) => ReactNode
  stored: Written | null
}

function dollars(value: number): string {
  return `$${value.toFixed(value < 0.1 ? 3 : 2)}`
}

/**
 * The two steps every request to Claude goes through: see exactly what would be sent and
 * what it would cost, then send it. Nothing leaves the machine on the first step.
 */
export function AskClaude<Written>({ previewUrl, sendUrl, request, stale, children, stored }: Props<Written>) {
  const [quote, setQuote] = useState<{ of: unknown; quote: NotesQuote } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const job = useJob<Written>()
  const written = job.job?.result ?? stored
  const current = quote && quote.of === stale ? quote.quote : null

  const preview = () => {
    setError(null)
    api
      .post<NotesQuote>(previewUrl, request)
      .then((found) => setQuote({ of: stale, quote: found }))
      .catch((reason: unknown) => setError(message(reason)))
  }
  const send = (force: boolean) =>
    job.start(() => api.post<Job<Written>>(sendUrl, { ...request, force, previewed: current?.payload_hash }))

  return (
    <>
      <div className={styles.actions}>
        <Button variant={current ? 'outline' : 'primary'} disabled={job.busy} onClick={preview}>
          See what would be sent
        </Button>
        {current && !current.over_cap && (
          <Button variant="primary" disabled={job.busy} onClick={() => send(false)}>
            Send these numbers
          </Button>
        )}
        {current?.over_cap && (
          <Button disabled={job.busy} onClick={() => send(true)}>
            Send anyway, past the cap
          </Button>
        )}
      </div>
      {current && (
        <div className={styles.quote}>
          <p className="small">
            About {current.input_tokens.toLocaleString()} tokens to {current.model}, roughly{' '}
            <strong>{dollars(current.cost_usd)}</strong>. Spent this month: {dollars(current.spent_this_month_usd)} of{' '}
            {dollars(current.cap_usd)}.{current.over_cap && <strong> This would pass the cap.</strong>}
          </p>
          <p className="small muted">API key: {current.key_status}.</p>
          <details>
            <summary>Exactly what would be sent</summary>
            <pre tabIndex={0}>{current.payload}</pre>
          </details>
        </div>
      )}
      {job.busy && <Progress job={job.job} />}
      {(error ?? job.error) && <p role="alert">{error ?? job.error}</p>}
      {written && children(written)}
    </>
  )
}

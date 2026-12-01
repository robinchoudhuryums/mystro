import { useId, useState } from 'react'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { AnalysisPage, Job, NotesQuote, NotesView } from '../api/types'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import styles from './MixNotes.module.css'

function dollars(value: number): string {
  return `$${value.toFixed(value < 0.1 ? 3 : 2)}`
}

function Written({ notes }: { notes: NotesView }) {
  const { body } = notes
  const served = notes.served_by === notes.model ? notes.served_by : `${notes.served_by}, as a fallback`
  return (
    <div className={styles.written}>
      <p className={styles.summary}>{body.summary}</p>
      <ol className={styles.issues}>
        {body.issues.map((issue) => (
          <li key={issue.title}>
            <h3>
              {issue.title} <span className="label">{issue.impact} impact</span>
            </h3>
            <p>{issue.what}</p>
            <dl>
              <dt>Evidence</dt>
              <dd>{issue.evidence}</dd>
              <dt>In the mix</dt>
              <dd>{issue.fix_in_mix}</dd>
              <dt>In the master</dt>
              <dd>{issue.fix_in_master}</dd>
            </dl>
          </li>
        ))}
      </ol>
      {body.already_good.length > 0 && (
        <>
          <h3>Already working</h3>
          <ul>
            {body.already_good.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
      {body.caveats.length > 0 && (
        <>
          <h3>Caveats</h3>
          <ul>
            {body.caveats.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
      <p className="small muted">
        {served}, {notes.cached ? 'a stored answer at no charge' : dollars(notes.cost_usd)}. Written from
        measurements only; the model did not hear the audio.
      </p>
    </div>
  )
}

/** Opt-in mix notes: see exactly what would be sent and its cost, then send it. */
export function MixNotes({ page }: { page: AnalysisPage }) {
  const id = useId()
  const setup = page.notes_setup
  const [intent, setIntent] = useState('')
  const [model, setModel] = useState(setup.default_model)
  const [quote, setQuote] = useState<NotesQuote | null>(null)
  const [error, setError] = useState<string | null>(null)
  const job = useJob<NotesView>()
  const notes = job.job?.result ?? page.notes
  const asked = { intent, model }

  const preview = () => {
    setError(null)
    api
      .post<NotesQuote>(`/api/runs/${page.run.id}/notes/preview`, asked)
      .then(setQuote)
      .catch((reason: unknown) => setError(message(reason)))
  }

  const send = (force: boolean) =>
    job.start(() =>
      api.post<Job<NotesView>>(`/api/runs/${page.run.id}/notes`, { ...asked, force, previewed: quote?.payload_hash }),
    )

  return (
    <Panel title="Mix notes from Claude" tone="accent" status={notes ? 'Written' : 'Optional'}>
      <p className="small">
        Claude reads these numbers and suggests what to change in Logic. Only measurements are sent, never audio, and
        you see what would be sent and its cost first.
      </p>
      <label htmlFor={`${id}-intent`} className={styles.field}>
        <span className="label">What are you going for?</span>
        <input
          id={`${id}-intent`}
          type="text"
          value={intent}
          placeholder="Dark and heavy, vocal up front"
          onChange={(event) => {
            setIntent(event.target.value)
            setQuote(null)
          }}
        />
      </label>
      <label htmlFor={`${id}-model`} className={styles.field}>
        <span className="label">Model</span>
        <select
          id={`${id}-model`}
          value={model}
          onChange={(event) => {
            setModel(event.target.value)
            setQuote(null)
          }}
        >
          {setup.models.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </label>
      <div className={styles.actions}>
        <Button variant={quote ? 'outline' : 'primary'} disabled={job.busy} onClick={preview}>
          See what would be sent
        </Button>
        {quote && !quote.over_cap && (
          <Button variant="primary" disabled={job.busy} onClick={() => send(false)}>
            Send these numbers
          </Button>
        )}
        {quote?.over_cap && (
          <Button disabled={job.busy} onClick={() => send(true)}>
            Send anyway, past the cap
          </Button>
        )}
      </div>
      {quote && (
        <div className={styles.quote}>
          <p className="small">
            About {quote.input_tokens.toLocaleString()} tokens to {quote.model}, roughly{' '}
            <strong>{dollars(quote.cost_usd)}</strong>. Spent this month: {dollars(quote.spent_this_month_usd)} of{' '}
            {dollars(quote.cap_usd)}.{quote.over_cap && <strong> This would pass the cap.</strong>}
          </p>
          <p className="small muted">API key: {quote.key_status}.</p>
          <details>
            <summary>Exactly what would be sent</summary>
            <pre tabIndex={0}>{quote.payload}</pre>
          </details>
        </div>
      )}
      {job.busy && <Progress job={job.job} />}
      {(error ?? job.error) && <p role="alert">{error ?? job.error}</p>}
      {notes && <Written notes={notes} />}
    </Panel>
  )
}

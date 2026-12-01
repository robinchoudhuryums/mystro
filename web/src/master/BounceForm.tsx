import { useId, useState } from 'react'
import type { DragEvent } from 'react'
import { api } from '../api/client'
import type { JobHandle } from '../api/jobs'
import { useJob } from '../api/jobs'
import type { GenreChoice, Job, MasterChoices, ReferenceSuggestion, RunRow, RunStarted } from '../api/types'
import { Button } from '../ui/Button'
import { Progress } from '../ui/Progress'
import styles from './BounceForm.module.css'

const ACCEPT = '.wav,.aif,.aiff,.flac'
const CURVE = 'curve'

interface Props {
  choices: MasterChoices
  recent: RunRow[]
  job: JobHandle<RunStarted>
  /** Start from a bounce MasterBench already has, by the id of one of its runs. */
  fromRun?: string
  genre?: string | null
}

/** What to match to when the user has not said: the default, the closest, or the curve. */
function usual(genre: GenreChoice | undefined, preferClosest: boolean): string {
  const first = genre?.references[0]
  if (!genre || !first) return genre?.has_curve ? CURVE : ''
  return preferClosest ? genre.closest : first.spec
}

function when(stamp: string): string {
  return new Date(stamp).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

/** Choose a bounce and how to master it. Submitting starts a job on `job`. */
export function BounceForm({ choices, recent, job, fromRun, genre: startGenre }: Props) {
  const id = useId()
  const [file, setFile] = useState<File | null>(null)
  const [runId, setRunId] = useState(fromRun ?? '')
  const [over, setOver] = useState(false)
  const [genre, setGenre] = useState(startGenre ?? choices.default_genre ?? choices.genres[0]?.name ?? '')
  const [chosen, setChosen] = useState<Record<string, string>>({})
  const [lufs, setLufs] = useState(String(choices.targets.lufs))
  const [ceiling, setCeiling] = useState(String(choices.targets.true_peak_dbtp))
  const [pre, setPre] = useState('')
  const [post, setPost] = useState('')
  const suggest = useJob<{ suggestions: ReferenceSuggestion[] }>()
  // What the suggestions were asked for. For any other bounce or genre they say nothing.
  const [askedFor, setAskedFor] = useState<string | null>(null)
  const asking = `${genre}|${runId}|${file ? `${file.name}|${file.size}|${file.lastModified}` : ''}`
  const asked = askedFor === asking

  const current = choices.genres.find((option) => option.name === genre)
  const references = current?.references ?? []

  const reference = chosen[genre] ?? usual(current, choices.prefer_closest)

  const hasSource = file !== null || runId !== ''
  const canMaster = hasSource && reference !== '' && !job.busy

  const submit = (action: 'master' | 'analyze') => {
    const form = new FormData()
    if (file) form.set('file', file)
    else form.set('run_id', runId)
    if (genre) form.set('genre', genre)
    if (action === 'master') {
      form.set('mode', reference === CURVE ? 'curve' : 'matchering')
      if (reference !== CURVE) form.set('reference', reference)
      form.set('target_lufs', lufs)
      form.set('ceiling_dbtp', ceiling)
      if (pre) form.set('pre_chain', pre)
      if (post) form.set('post_chain', post)
    }
    job.start(() => api.post<Job<RunStarted>>(`/api/${action}`, form))
  }

  const source = () => {
    const form = new FormData()
    if (file) form.set('file', file)
    else form.set('run_id', runId)
    form.set('genre', genre)
    return form
  }
  const suggested = asked ? suggest.job?.result?.suggestions : undefined

  const onDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault()
    setOver(false)
    const dropped = event.dataTransfer.files[0]
    if (dropped) {
      setFile(dropped)
      setRunId('')
    }
  }

  return (
    <form className={styles.form} onSubmit={(event) => event.preventDefault()}>
      <label
        htmlFor={`${id}-file`}
        className={over ? styles.dropOver : styles.drop}
        onDragOver={(event) => {
          event.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
      >
        <span className="label">Input</span>
        <span className={styles.dropTitle}>{file ? file.name : 'Drop a bounce here, or choose a file'}</span>
        <span className="small muted">WAV, AIFF or FLAC, straight from Logic. The file is copied; the original is never changed.</span>
        <input
          id={`${id}-file`}
          type="file"
          accept={ACCEPT}
          className={styles.file}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null)
            setRunId('')
          }}
        />
      </label>

      {recent.length > 0 && (
        <label className={styles.field}>
          <span className="label">Or a bounce you already brought in</span>
          <select
            value={file ? '' : runId}
            className={styles.select}
            onChange={(event) => {
              setRunId(event.target.value)
              setFile(null)
            }}
          >
            <option value="">Choose one</option>
            {recent.map((run) => (
              <option key={run.id} value={run.id}>
                {run.title}, {run.kind === 'master' ? 'mastered' : 'analyzed'} {when(run.created_at)}
              </option>
            ))}
          </select>
        </label>
      )}

      <div className={styles.field}>
        <span className="label" id={`${id}-genre`}>
          Genre
        </span>
        <div role="group" aria-labelledby={`${id}-genre`} className={styles.segmented}>
          {choices.genres.map((option) => (
            <button
              key={option.name}
              type="button"
              aria-pressed={option.name === genre}
              onClick={() => setGenre(option.name)}
            >
              {option.name}
            </button>
          ))}
        </div>
      </div>

      <label className={styles.field}>
        <span className="label">Match it to</span>
        <select
          value={reference}
          className={styles.select}
          disabled={reference === ''}
          onChange={(event) => setChosen({ ...chosen, [genre]: event.target.value })}
        >
          {reference === '' && <option value="">No references in this genre yet</option>}
          {references.map((option) => (
            <option key={option.spec} value={option.spec}>
              {option.name}
              {option.is_default ? ' (default)' : ''}, {option.lufs.toFixed(1)} LUFS
              {option.quality === 'poor' ? ', poor quality' : ''}
            </option>
          ))}
          {current && references.length > 0 && <option value={current.closest}>The closest reference to this mix</option>}
          {current?.has_curve && <option value={CURVE}>The {genre} target curve</option>}
        </select>
        {reference === '' && (
          <span className="small muted">
            Add one with <code>masterbench ref add FILE --genre {genre || 'GENRE'}</code>. You can still analyze.
          </span>
        )}
      </label>

      {references.length > 1 && (
        <div className={styles.suggest}>
          <div>
            <Button
              disabled={!hasSource || suggest.busy || job.busy}
              onClick={() => {
                setAskedFor(asking)
                suggest.start(() => api.post<Job<{ suggestions: ReferenceSuggestion[] }>>('/api/master/suggest', source()))
              }}
            >
              Suggest references for this bounce
            </Button>
          </div>
          {asked && suggest.busy && <Progress job={suggest.job} />}
          {asked && suggest.error && <p role="alert">{suggest.error}</p>}
          {suggested && (
            <ul>
              {suggested.map((found) => (
                <li key={found.spec}>
                  <button type="button" aria-pressed={reference === found.spec} onClick={() => setChosen({ ...chosen, [genre]: found.spec })}>
                    <span className={styles.suggestName}>{found.name}</span>
                    <span className="small muted">
                      {found.why}, similarity {found.similarity.toFixed(2)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <details className={styles.more}>
        <summary>More options</summary>
        <div className={styles.grid}>
          <label className={styles.field}>
            <span className="label">Loudness, LUFS</span>
            <input type="number" step="0.5" value={lufs} className={styles.select} onChange={(event) => setLufs(event.target.value)} />
          </label>
          <label className={styles.field}>
            <span className="label">True-peak ceiling, dBTP</span>
            <input type="number" step="0.1" value={ceiling} className={styles.select} onChange={(event) => setCeiling(event.target.value)} />
          </label>
          <label className={styles.field}>
            <span className="label">Chain before matching</span>
            <select value={pre} className={styles.select} onChange={(event) => setPre(event.target.value)}>
              <option value="">None</option>
              {choices.chains.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <label className={styles.field}>
            <span className="label">Chain after matching</span>
            <select value={post} className={styles.select} onChange={(event) => setPost(event.target.value)}>
              <option value="">None</option>
              {choices.chains.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        </div>
      </details>

      <div className={styles.actions}>
        <Button variant="primary" disabled={!canMaster} onClick={() => submit('master')}>
          Master
        </Button>
        <Button disabled={!hasSource || job.busy} onClick={() => submit('analyze')}>
          Analyze only
        </Button>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </form>
  )
}

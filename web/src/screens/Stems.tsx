import { useEffect, useId, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob, useResult } from '../api/jobs'
import type { DiagnosisView, Job, MasterChoices, RunStarted, StemsPage } from '../api/types'
import { NoRun } from '../run/NoRun'
import { RunPicker } from '../run/RunPicker'
import { useCurrentRun } from '../run/currentRun'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import layout from './Compare.module.css'
import styles from './Stems.module.css'

const signed = (value: number) => `${value > 0 ? '+' : ''}${value.toFixed(1)}`

interface RebalanceResult extends RunStarted {
  trim_db: number
  separated: boolean
}

function Rebalance({ page, choices }: { page: StemsPage; choices: MasterChoices | null }) {
  const navigate = useNavigate()
  const job = useJob<RebalanceResult>()
  const [gains, setGains] = useState<Record<string, number>>({})
  const genre = choices?.genres.find((option) => option.name === page.run.genre)
  const usual = genre?.references[0] ? (choices?.prefer_closest ? genre.closest : genre.references[0].spec) : ''
  const [picked, setPicked] = useState<string | null>(null)
  const reference = picked ?? usual
  const stemSet = page.sets.find((found) => found.name === page.selected)
  const levels = page.diagnosis?.levels_db ?? {}
  const limit = page.gain_limit_db
  const done = job.job?.result

  useEffect(() => {
    if (done) navigate(`/?run=${done.run_id}`)
  }, [done, navigate])

  if (!stemSet) return null
  const moved = Object.values(gains).some((gain) => gain !== 0)
  const start = () =>
    job.start(() =>
      api.post<Job<RebalanceResult>>(`/api/runs/${page.run.id}/stems/rebalance`, {
        set: stemSet.name,
        gains_db: gains,
        reference,
      }),
    )

  return (
    <Panel hero title="Stems" status={stemSet.separated ? 'Separated: estimates' : 'From Logic'}>
      <ul className={styles.stems}>
        {stemSet.stems.map((stem) => {
          const gain = gains[stem.name] ?? 0
          return (
            <li key={stem.name} className={gain !== 0 ? styles.moved : undefined}>
              <div className={styles.name}>
                <div className={styles.strong}>{stem.name}</div>
                <div className="mono small muted">
                  {levels[stem.name] !== undefined ? `${signed(levels[stem.name])} dB in the mix` : stem.role}
                </div>
              </div>
              <label className={styles.gain}>
                <span className={styles.hidden}>{stem.name} gain in dB</span>
                <input
                  type="range"
                  min={-limit}
                  max={limit}
                  step={0.5}
                  value={gain}
                  onChange={(event) => setGains({ ...gains, [stem.name]: Number(event.target.value) })}
                />
                <span className="mono">{signed(gain)} dB</span>
              </label>
              {stem.role === 'vocals' && (
                <Link to="/vocal" className={styles.link}>
                  Tune
                </Link>
              )}
            </li>
          )
        })}
      </ul>
      <p className="small muted">
        Each stem moves up to {limit} dB either way. If the new balance would clip, the whole mix is turned down to
        fit. The bounce itself is never changed; the result is a new master of this track.
      </p>
      <div className={styles.go}>
        <label className={styles.field}>
          <span className="label">Match it to</span>
          <select value={reference} disabled={!genre?.references.length} onChange={(event) => setPicked(event.target.value)}>
            {!genre?.references.length && <option value="">No references in this genre yet</option>}
            {genre?.references.map((option) => (
              <option key={option.spec} value={option.spec}>
                {option.name}
                {option.is_default ? ' (default)' : ''}
              </option>
            ))}
            {genre && genre.references.length > 0 && <option value={genre.closest}>The closest reference</option>}
          </select>
        </label>
        <Button variant="primary" disabled={job.busy || !moved || !reference} onClick={start}>
          Rebalance and master
        </Button>
        <Link to={`/compare?run=${page.run.id}&stems=1`} className={styles.link}>
          Hear each stem alone
        </Link>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

function Balance({ page, onCompared }: { page: StemsPage; onCompared: (found: DiagnosisView) => void }) {
  const job = useJob<DiagnosisView>()
  const found = job.job?.result ?? page.diagnosis
  const compared = job.job?.result

  useEffect(() => {
    if (compared) onCompared(compared)
  }, [compared, onCompared])

  if (!found) return null
  return (
    <Panel title="How it sits" status={found.compared ? 'Against the reference' : undefined}>
      <ul className={styles.ratios}>
        {found.ratios.map((ratio) => (
          <li key={ratio.key}>
            <div className={styles.ratioRow}>
              <span className={styles.strong}>{ratio.label}</span>
              <span className="mono">{signed(ratio.value_db)} dB</span>
            </div>
            {ratio.reference_db !== null && (
              <div className="small muted">
                {Math.abs(ratio.value_db - ratio.reference_db).toFixed(1)} {ratio.value_db < ratio.reference_db ? 'lower' : 'higher'}{' '}
                than in the reference, where it sits at {signed(ratio.reference_db)}.
              </div>
            )}
          </li>
        ))}
      </ul>
      {found.flags.map((flag) => (
        <p key={flag.code + flag.message} className={styles.flag}>
          {flag.message}
        </p>
      ))}
      {found.warning && <p className="small muted">{found.warning}</p>}
      {found.reconstruction_db !== null && (
        <p className="small muted">The stems add up to within {Math.round(found.reconstruction_db)} dB of the mix.</p>
      )}
      {!found.compared && page.run.genre && page.selected && (
        <div>
          <Button
            disabled={job.busy}
            onClick={() =>
              job.start(() => api.post<Job<DiagnosisView>>(`/api/runs/${page.run.id}/stems/compare`, { set: page.selected }))
            }
          >
            Compare with the reference's balance
          </Button>
          <p className="small muted">This separates the reference first, which takes a few minutes.</p>
        </div>
      )}
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

function Separate({ page, onDone }: { page: StemsPage; onDone: () => void }) {
  const job = useJob<{ set: string }>()
  const [model, setModel] = useState(page.default_model)
  useResult(job.job?.result, onDone)

  return (
    <Panel title="No stems for this track?" tone="empty">
      <p className="small muted">
        Separate the bounce into parts with a model. It takes a few minutes (the first use downloads the model), and
        separated stems are estimates: fine for checking the balance, rough for anything you release.
      </p>
      <label className={styles.field}>
        <span className="label">Model</span>
        <select value={model} onChange={(event) => setModel(event.target.value)}>
          {page.models.map((option) => (
            <option key={option.key} value={option.key}>
              {option.key}: {option.stems.join(', ')}
            </option>
          ))}
        </select>
      </label>
      <div>
        <Button disabled={job.busy} onClick={() => job.start(() => api.post<Job<{ set: string }>>(`/api/runs/${page.run.id}/stems/separate`, { model }))}>
          Separate this bounce
        </Button>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

/** Bring in stems exported from Logic. Used with or without a run on screen. */
export function ImportStems({ genres }: { genres: string[] }) {
  const id = useId()
  const navigate = useNavigate()
  const job = useJob<RunStarted>()
  const [files, setFiles] = useState<File[]>([])
  const [bounce, setBounce] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [genre, setGenre] = useState('')
  const done = job.job?.result?.run_id

  useEffect(() => {
    if (done) navigate(`/stems?run=${done}`)
  }, [done, navigate])

  const start = () => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    if (bounce) form.set('mix', bounce)
    form.set('title', title)
    if (genre) form.set('genre', genre)
    job.start(() => api.post<Job<RunStarted>>('/api/stems/import', form))
  }

  return (
    <Panel title="Stems from Logic">
      <p className="small muted">
        Export the stems from the same start point, so they line up. They are copied in; the files themselves are
        left alone.
      </p>
      <label htmlFor={`${id}-stems`} className={styles.field}>
        <span className="label">The stems: choose all of them at once</span>
        <input id={`${id}-stems`} type="file" multiple accept=".wav,.aif,.aiff,.flac" onChange={(event) => setFiles(Array.from(event.target.files ?? []))} />
        {files.length > 0 && <span className="small muted">{files.map((file) => file.name).join(', ')}</span>}
      </label>
      <label htmlFor={`${id}-bounce`} className={styles.field}>
        <span className="label">The bounce they belong to, if you have it</span>
        <input id={`${id}-bounce`} type="file" accept=".wav,.aif,.aiff,.flac" onChange={(event) => setBounce(event.target.files?.[0] ?? null)} />
      </label>
      <label className={styles.field}>
        <span className="label">Track title</span>
        <input type="text" value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label className={styles.field}>
        <span className="label">Genre</span>
        <select value={genre} onChange={(event) => setGenre(event.target.value)}>
          <option value="">Not set</option>
          {genres.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </label>
      <div>
        <Button disabled={job.busy || files.length < 2 || !title.trim()} onClick={start}>
          Bring them in
        </Button>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

export function Stems() {
  const { runId, recent, ready, error, choose } = useCurrentRun()
  // The stem set picked, with the run it was picked for: another run has other sets.
  const [picked, setPicked] = useState<{ run: string | null; set: string } | null>(null)
  const setName = picked && picked.run === runId ? picked.set : null
  const [version, setVersion] = useState(0)
  const [choices, setChoices] = useState<MasterChoices | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [loaded, setLoaded] = useState<{ key: string; page: StemsPage | null; error: string | null } | null>(null)
  const key = `${runId}|${setName}|${version}`

  useEffect(() => {
    api.get<MasterChoices>('/api/master/choices').then(setChoices, (reason: unknown) => setProblem(message(reason)))
  }, [])

  useEffect(() => {
    if (!runId) return
    let current = true
    const query = setName ? `?set=${encodeURIComponent(setName)}` : ''
    api.get<StemsPage>(`/api/runs/${runId}/stems${query}`).then(
      (page) => current && setLoaded({ key, page, error: null }),
      (reason: unknown) => current && setLoaded({ key, page: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
    // `key` stands for everything the request depends on.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const genres = choices?.genres.map((genre) => genre.name) ?? []
  if (ready && !runId) {
    return (
      <>
        <NoRun title="No stems yet." unread={error} />
        <ImportStems genres={genres} />
      </>
    )
  }
  const page = loaded?.page
  if (loaded?.error && !page) return <NoRun title="That run is not here." problem={loaded.error} />
  if (!page) return <ScreenHeader meta={['Loading']} title="Laying the stems out." lede="Reading the run and its stems." />

  const current = page.sets.find((found) => found.name === page.selected)
  const refresh = () => setVersion((count) => count + 1)
  return (
    <>
      <ScreenHeader
        meta={[page.run.title, current ? `${current.stems.length} stems` : 'No stems', current ? (current.separated ? 'Separated' : 'From Logic') : 'Mix only']}
        title={`${page.run.title}, taken apart.`}
        lede="Nudge the balance of the stems and master the result as a new version. The bounce itself is never changed."
        actions={
          <RunPicker
            runId={page.run.id}
            recent={recent}
            onChoose={choose}
          />
        }
      />
      {problem && <p role="alert">{problem}</p>}
      {page.sets.length > 1 && (
        <div role="group" aria-label="Stem source" className={styles.sets}>
          {page.sets.map((found) => (
            <button key={found.name} type="button" aria-pressed={found.name === page.selected} onClick={() => setPicked({ run: runId, set: found.name })}>
              {found.separated ? `Separated (${found.name})` : 'From Logic'}
            </button>
          ))}
        </div>
      )}
      <div className={layout.columns}>
        <div className={layout.main}>
          <Rebalance key={`${page.run.id}-${page.selected}`} page={page} choices={choices} />
          {!current && (
            <Panel hero title="Stems">
              <p>This track has no stems yet. Bring them in from Logic, or separate the bounce.</p>
            </Panel>
          )}
        </div>
        <div className={layout.side}>
          <Balance key={`${page.run.id}-${page.selected}-${version}`} page={page} onCompared={() => undefined} />
          <Panel title="Kick and bass">
            <p className="small muted">
              With drum and bass stems, the low-end report can say whether the bass fights the kick. Open Analyze and
              measure the low end again.
            </p>
            <div>
              <Link to={`/analyze?run=${page.run.id}`} className={styles.link}>
                See the low end
              </Link>
            </div>
          </Panel>
          <Separate key={page.run.id} page={page} onDone={refresh} />
          <ImportStems genres={genres} />
        </div>
      </div>
    </>
  )
}

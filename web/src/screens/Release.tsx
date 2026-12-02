import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob, useResult } from '../api/jobs'
import type { Job, ReleasePage, VersionsView } from '../api/types'
import { NoRun } from '../run/NoRun'
import { RunPicker } from '../run/RunPicker'
import { useCurrentRun } from '../run/currentRun'
import { Button } from '../ui/Button'
import ui from '../ui/Fields.module.css'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import layout from './Compare.module.css'
import styles from './Release.module.css'

const WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine']
const count = (n: number, noun: string) => `${WORDS[n] ?? n} ${noun}${n === 1 ? '' : 's'}`

function Mark({ passed }: { passed: boolean | null }) {
  if (passed === true) {
    return (
      <span className={styles.pass}>
        <svg role="img" aria-label="Passed" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 8.5l3.2 3.2L13 5" />
        </svg>
      </span>
    )
  }
  if (passed === false) {
    return (
      <span role="img" aria-label="Needs a look" className={styles.fail}>
        !
      </span>
    )
  }
  return <span role="img" aria-label="Not checked yet" className={styles.open} />
}

const day = (stamp: string) => new Date(stamp).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

function Versions({ page, onMade }: { page: ReleasePage; onMade: () => void }) {
  const job = useJob<VersionsView>()
  const made = job.job?.result ?? page.versions
  const [picked, setPicked] = useState<string | null>(null)
  const set = page.sets.some((option) => option.name === picked) ? picked : (page.sets[0]?.name ?? null)
  useResult(job.job?.result, onMade)

  return (
    <Panel title="Instrumental and a cappella" status={made ? `From ${made.separated ? 'separated' : 'Logic'} stems` : undefined}>
      <p className="small muted">Both get exactly the processing the master got, so together they add up to it.</p>
      {made && (
        <>
          <ul className={ui.rows}>
            {made.versions.map((version) => (
              <li key={version.name}>
                <span>
                  <span className={ui.strong}>{version.name}</span> <span className="mono small muted">{version.lufs_i.toFixed(1)} LUFS</span>
                </span>
                <a href={version.url} download className={ui.link}>
                  Save a copy
                </a>
              </li>
            ))}
          </ul>
          <p className="small muted">Together they match the master to within {Math.round(made.sum_error_db)} dB.</p>
          {made.flags.map((flag) => (
            <p key={flag.code} className={ui.flag}>
              {flag.message}
            </p>
          ))}
        </>
      )}
      {page.sets.length > 1 && (
        <label className={ui.field}>
          <span className="label">From which stems</span>
          <select value={set ?? ''} onChange={(event) => setPicked(event.target.value)}>
            {page.sets.map((option) => (
              <option key={option.name} value={option.name}>
                {option.separated ? `Separated with ${option.source}` : 'From Logic'}, {day(option.created_at)}
              </option>
            ))}
          </select>
        </label>
      )}
      {page.has_stems ? (
        <div>
          <Button disabled={job.busy || !page.has_master} onClick={() => job.start(() => api.post<Job<VersionsView>>(`/api/runs/${page.run.id}/versions`, { set }))}>
            {made ? 'Make them again' : 'Make them'}
          </Button>
        </div>
      ) : (
        <p className="small">
          This needs stems.{' '}
          <Link to={`/stems?run=${page.run.id}`} style={{ textDecoration: 'underline' }}>
            Bring them in or separate the bounce
          </Link>
          .
        </p>
      )}
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

export function Release() {
  const { runId, recent, ready, error, choose } = useCurrentRun()
  const [version, setVersion] = useState(0)
  const [loaded, setLoaded] = useState<{ id: string; page: ReleasePage | null; error: string | null } | null>(null)

  useEffect(() => {
    if (!runId) return
    let current = true
    api.get<ReleasePage>(`/api/runs/${runId}/release`).then(
      (page) => current && setLoaded({ id: runId, page, error: null }),
      (reason: unknown) => current && setLoaded({ id: runId, page: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
  }, [runId, version])

  if (ready && !runId) return <NoRun title="Nothing to release yet." unread={error} />
  if (loaded?.id === runId && loaded?.error) return <NoRun title="That run is not here." problem={loaded.error} />
  const page = loaded?.id === runId ? loaded.page : null
  if (!page) return <ScreenHeader meta={['Loading']} title="Going through the checks." lede="Opening the run." />

  const passed = page.checklist.filter((item) => item.passed === true).length
  const failed = page.checklist.filter((item) => item.passed === false).length
  const open = page.checklist.filter((item) => item.passed === null).length
  const title = !page.has_master ? `${page.run.title} is not mastered yet.` : failed + open === 0 ? `${page.run.title} is ready to go.` : `${page.run.title} is nearly ready to go.`
  const lede = [`${count(passed, 'check')} passed`, failed ? `${count(failed, 'check').toLowerCase()} need${failed === 1 ? 's' : ''} a look` : null, open ? `${count(open, 'check').toLowerCase()} ${open === 1 ? 'has' : 'have'} not been done yet` : null]
    .filter(Boolean)
    .join(', ')

  return (
    <>
      <ScreenHeader
        meta={[page.run.title, `${passed} passed`, `${failed} to look at`, `${open} to do`]}
        title={title}
        lede={`${lede}.`}
        actions={<RunPicker runId={page.run.id} recent={recent} onChoose={choose} />}
      />
      <div className={layout.columns}>
        <div className={layout.main}>
          <Panel hero title="Before you upload">
            <ul className={styles.checks}>
              {page.checklist.map((item) => (
                <li key={item.text} className={item.passed === false ? styles.look : item.passed === null ? styles.todo : undefined}>
                  <Mark passed={item.passed} />
                  <span className={styles.text}>{item.text}</span>
                  {item.passed === null && (
                    <Link to={`/compare?run=${page.run.id}`} className={ui.link}>
                      Do it in Compare
                    </Link>
                  )}
                </li>
              ))}
            </ul>
            <p className="small muted">
              A blind test against the mix is the last check worth doing: two minutes in{' '}
              <Link to={`/compare?run=${page.run.id}`} style={{ textDecoration: 'underline' }}>
                Compare
              </Link>{' '}
              tells you whether mastering helped.
            </p>
          </Panel>
        </div>
        <div className={layout.side}>
          <Panel title="Files">
            {page.files.length === 0 && <p className="muted">This run was only analyzed, so there is no master file.</p>}
            <ul className={ui.rows}>
              {page.files.map((file) => (
                <li key={file.name}>
                  <span className={ui.strong}>{file.label}</span>
                  <a href={file.url} download className={ui.link}>
                    Save a copy
                  </a>
                </li>
              ))}
            </ul>
          </Panel>
          <Versions key={page.run.id} page={page} onMade={() => setVersion((n) => n + 1)} />
        </div>
      </div>
    </>
  )
}

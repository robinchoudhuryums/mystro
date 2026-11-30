import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { MasterChoices, RunRow, RunStarted, RunView } from '../api/types'
import { BounceForm } from '../master/BounceForm'
import { FilesPanel, Findings, LoudnessPanel, ReferencePanel } from '../master/panels'
import { ago, lede, meta } from '../master/words'
import { PlayerPanel } from '../player/PlayerPanel'
import { usePlayer } from '../player/usePlayer'
import { remember } from '../run/currentRun'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'
import styles from './Master.module.css'

function Result({ run, choices, recent }: { run: RunView; choices: MasterChoices | null; recent: RunRow[] }) {
  const navigate = useNavigate()
  const { player, state } = usePlayer(run.sources, run.selected)
  const next = useJob<RunStarted>()
  const nextId = next.job?.result?.run_id

  useEffect(() => {
    if (nextId) navigate(`/?run=${nextId}`)
  }, [nextId, navigate])

  const mastered = run.kind === 'master'
  return (
    <>
      <ScreenHeader
        meta={meta(run)}
        title={mastered ? `${run.title} is ready.` : `${run.title}, measured.`}
        lede={lede(run)}
        actions={
          <Link to="/" className={styles.another}>
            Master another bounce
          </Link>
        }
      />
      <div className={styles.columns}>
        <div className={styles.main}>
          <Panel hero>
            <PlayerPanel player={player} state={state} track={run.track} sections={run.sections} />
          </Panel>
          <Findings findings={run.findings} player={player} />
        </div>
        <div className={styles.side}>
          <LoudnessPanel run={run} />
          <ReferencePanel reference={run.reference} level={run.loudness.reference?.lufs} />
          <FilesPanel run={run} />
          {choices && (
            <Panel title={mastered ? 'Master it again' : 'Master it'} tone="empty">
              <BounceForm key={run.id} choices={choices} recent={recent} job={next} fromRun={run.id} genre={run.genre} />
            </Panel>
          )}
        </div>
      </div>
    </>
  )
}

function Start({ choices, recent }: { choices: MasterChoices | null; recent: RunRow[] }) {
  const navigate = useNavigate()
  const job = useJob<RunStarted>()
  const runId = job.job?.result?.run_id

  useEffect(() => {
    if (runId) navigate(`/?run=${runId}`)
  }, [runId, navigate])

  return (
    <>
      <ScreenHeader
        meta={['Mix in', 'Master out', choices ? `${choices.targets.lufs} LUFS / ${choices.targets.true_peak_dbtp.toFixed(1)} dBTP` : 'Loading']}
        title="Master a bounce."
        lede="Drop a mix from Logic. It is matched to a reference, brought to the loudness target and limited under the ceiling, then you hear it against the mix at one level."
      />
      <div className={styles.columns}>
        <div className={styles.main}>
          <Panel hero title="New master">
            {choices ? <BounceForm choices={choices} recent={recent} job={job} /> : <p className="label">Loading</p>}
          </Panel>
        </div>
        <div className={styles.side}>
          <Panel title="Recent" status={recent.length ? `${recent.length}` : undefined}>
            {recent.length === 0 && <p className="muted">Nothing yet. Your masters and analyses will be listed here.</p>}
            <ul className={styles.recent}>
              {recent.slice(0, 8).map((run) => (
                <li key={run.id}>
                  <Link to={`/?run=${run.id}`}>
                    <span>{run.title}</span>
                    <span className="label">
                      {run.kind === 'master' ? 'Mastered' : 'Analyzed'} {ago(run.created_at)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </>
  )
}

export function Master() {
  const [params] = useSearchParams()
  const runId = params.get('run')
  const [choices, setChoices] = useState<MasterChoices | null>(null)
  const [recent, setRecent] = useState<RunRow[]>([])
  const [loaded, setLoaded] = useState<{ id: string; run: RunView | null; error: string | null } | null>(null)

  useEffect(() => {
    let current = true
    api.get<MasterChoices>('/api/master/choices').then((found) => current && setChoices(found), () => undefined)
    api.get<RunRow[]>('/api/runs').then((found) => current && setRecent(found), () => undefined)
    if (runId) {
      remember(runId)
      api.get<RunView>(`/api/runs/${runId}`).then(
        (run) => current && setLoaded({ id: runId, run, error: null }),
        (reason: unknown) => current && setLoaded({ id: runId, run: null, error: message(reason) }),
      )
    }
    return () => {
      current = false
    }
  }, [runId])

  if (runId === null) return <Start choices={choices} recent={recent} />
  if (loaded === null || loaded.id !== runId) {
    return <ScreenHeader meta={['Loading']} title="Opening the run." lede="Reading its measurements and audio." />
  }
  if (loaded.run === null) {
    return (
      <>
        <ScreenHeader meta={['Not found']} title="That run is not here." lede={loaded.error ?? ''} />
        <Start choices={choices} recent={recent} />
      </>
    )
  }
  return <Result key={loaded.run.id} run={loaded.run} choices={choices} recent={recent} />
}

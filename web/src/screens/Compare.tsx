import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob, useResult } from '../api/jobs'
import type { ComparePage, FreshEarsDue, Job } from '../api/types'
import { PlayerPanel } from '../player/PlayerPanel'
import { usePlayer } from '../player/usePlayer'
import { NoRun } from '../run/NoRun'
import { RunPicker } from '../run/RunPicker'
import { useCurrentRun } from '../run/currentRun'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import styles from './Compare.module.css'

function day(stamp: string): string {
  return new Date(stamp).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

function AfterStreaming({ page }: { page: ComparePage }) {
  const streaming = page.streaming
  if (streaming === null) return null
  return (
    <Panel title="After streaming" status={`Master ${streaming.master_true_peak_dbtp.toFixed(1)} dBTP`}>
      <dl className={styles.facts}>
        {streaming.codecs.map((codec) => (
          <div key={codec.name}>
            <dt>{codec.label}</dt>
            <dd>{codec.true_peak_dbtp.toFixed(1)} dBTP</dd>
          </div>
        ))}
      </dl>
      <p className="small muted">True peak after each encoder and back. The encoded versions are in the list to hear.</p>
      <ul className={styles.notes}>
        {streaming.flags.map((flag) => (
          <li key={flag} className={styles.flag}>
            {flag}
          </li>
        ))}
        {streaming.platforms.map((gain) => (
          <li key={gain.platform}>{gain.message}</li>
        ))}
        {streaming.skipped.map((reason) => (
          <li key={reason} className="muted">
            Skipped {reason}
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Speakers({ page }: { page: ComparePage }) {
  if (page.speakers.length === 0) return null
  return (
    <Panel title="On other speakers">
      <ul className={styles.notes}>
        {page.speakers.map((sim) => (
          <li key={sim.name}>
            <span className={styles.strong}>{sim.label}:</span> {sim.message}
          </li>
        ))}
      </ul>
      <p className="small muted">{page.speaker_notice}</p>
    </Panel>
  )
}

interface FreshProps {
  page: ComparePage
  extras: string[]
  onOpen: (check: FreshEarsDue) => void
}

function FreshEars({ page, extras, onOpen }: FreshProps) {
  const [due, setDue] = useState<FreshEarsDue[]>([])
  const [said, setSaid] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    api.get<FreshEarsDue[]>('/api/fresh-ears').then(
      (found) => current && setDue(found),
      (reason: unknown) => current && setSaid(message(reason)),
    )
    return () => {
      current = false
    }
  }, [])

  const queue = () => {
    api
      .post('/api/fresh-ears', { run_id: page.run.id, extra: extras })
      .then(() => setSaid(`${page.run.title} is put aside. It will be offered here the next time you start MasterBench.`))
      .catch((reason: unknown) => setSaid(message(reason)))
  }

  const open = (check: FreshEarsDue) => {
    api.delete(`/api/fresh-ears/${check.track}`).catch((reason: unknown) => setSaid(message(reason)))
    setDue(due.filter((other) => other.track !== check.track))
    onOpen(check)
  }

  return (
    <Panel title="Fresh ears" tone="verse">
      {due.map((check) => (
        <div key={check.track} className={styles.due}>
          <p className="small">
            <span className={styles.strong}>{check.title}</span> was put aside on {day(check.queued_at)}. Listen
            again before trusting that choice.
          </p>
          <Button onClick={() => open(check)}>Check it blind now</Button>
        </div>
      ))}
      <p className="small">
        A choice made late in a long session is worth a second listen. Put this comparison aside and it comes back
        in a later session, ready for a blind test.
      </p>
      <div>
        <Button onClick={queue}>Put this aside for later</Button>
      </div>
      {said && <p role="status" className="small">{said}</p>}
    </Panel>
  )
}

interface AddProps {
  page: ComparePage
  extras: string[]
  stems: boolean
  onExtras: (ids: string[]) => void
  onStems: (on: boolean) => void
  onRendered: () => void
}

function AddVersions({ page, extras, stems, onExtras, onStems, onRendered }: AddProps) {
  const job = useJob<unknown>()
  // Once for each job that finishes, whatever function the parent hands down this render.
  useResult(job.job?.state === 'done' ? job.job.id : null, onRendered)

  const render = (what: 'streaming' | 'speakers') =>
    job.start(() => api.post<Job<unknown>>(`/api/runs/${page.run.id}/previews/${what}`))

  const toggle = (id: string, on: boolean) => onExtras(on ? [...extras, id] : extras.filter((other) => other !== id))

  return (
    <Panel title="Add to the comparison">
      {page.other_masters.length > 0 && (
        <fieldset className={styles.checks}>
          <legend className="label">Other masters of this track</legend>
          {page.other_masters.map((other) => (
            <label key={other.id}>
              <input type="checkbox" checked={extras.includes(other.id)} onChange={(event) => toggle(other.id, event.target.checked)} />
              {other.target_lufs !== null ? `At ${other.target_lufs} LUFS` : 'At reference loudness'}, {day(other.created_at)}
            </label>
          ))}
        </fieldset>
      )}
      {page.has_stems && (
        <label className={styles.check}>
          <input type="checkbox" checked={stems} onChange={(event) => onStems(event.target.checked)} />
          Each stem on its own
        </label>
      )}
      <div className={styles.actions}>
        <Button disabled={job.busy || !page.has_master} onClick={() => render('streaming')}>
          {page.streaming ? 'Encode again' : 'As the streaming services encode it'}
        </Button>
        <Button disabled={job.busy || !page.has_master} onClick={() => render('speakers')}>
          {page.speakers.length ? 'Simulate again' : 'On a phone, earbuds, a car'}
        </Button>
      </div>
      {!page.has_master && <p className="small muted">This run was only analyzed. Master it to hear it encoded or on other speakers.</p>}
      <Progress of={job} />
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

function Loaded({ page, children }: { page: ComparePage; children: ReactNode }) {
  const { player, state } = usePlayer(page.sources, page.selected)
  return (
    <div className={styles.columns}>
      <div className={styles.main}>
        <Panel hero>
          <PlayerPanel
            player={player}
            state={state}
            track={page.run.track}
            sections={page.sections}
            layout="list"
            freeLoop
            unavailable={page.unavailable}
          />
        </Panel>
        <AfterStreaming page={page} />
        <Speakers page={page} />
      </div>
      <div className={styles.side}>{children}</div>
    </div>
  )
}

export function Compare() {
  const { runId, recent, ready, error, choose } = useCurrentRun()
  // The other masters added, with the run they were added to: another run has other masters.
  const [added, setAdded] = useState<{ run: string | null; ids: string[] }>({ run: null, ids: [] })
  const extras = useMemo(() => (added.run === runId ? added.ids : []), [added, runId])
  const setExtras = useCallback((ids: string[]) => setAdded({ run: runId, ids }), [runId])
  const [params] = useSearchParams()
  const [stems, setStems] = useState(params.get('stems') !== null)
  const [version, setVersion] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; page: ComparePage | null; error: string | null } | null>(null)
  const key = `${runId}|${extras.join()}|${stems}|${version}`

  useEffect(() => {
    if (!runId) return
    let current = true
    const query = new URLSearchParams(extras.map((id) => ['extra', id]))
    if (stems) query.set('stems', 'true')
    api.get<ComparePage>(`/api/runs/${runId}/compare?${query}`).then(
      (page) => current && setLoaded({ key, page, error: null }),
      (reason: unknown) => current && setLoaded({ key, page: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
    // `key` stands for everything the request depends on.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const pick = useCallback(
    (id: string) => {
      setStems(false)
      choose(id)
    },
    [choose],
  )
  const rendered = useCallback(() => setVersion((count) => count + 1), [])

  if (ready && !runId) return <NoRun title="Nothing to compare yet." unread={error} />
  const page = loaded?.page
  if (loaded?.error && !page) return <NoRun title="That run is not here." problem={loaded.error} />
  if (!page) return <ScreenHeader meta={['Loading']} title="Lining the versions up." lede="Reading the run and its audio." />

  const openCheck = (check: FreshEarsDue) => {
    setStems(false)
    setAdded({ run: check.run_ids[0], ids: check.run_ids.slice(1) })
    choose(check.run_ids[0])
  }

  return (
    <>
      <ScreenHeader
        meta={[page.run.title, `${page.sources.length} versions`, 'One clock', 'Loudness matched']}
        title={`${page.run.title}, side by side.`}
        lede="Every version plays from one clock at one loudness, so switching changes only what you are comparing."
        actions={<RunPicker runId={page.run.id} recent={recent} onChoose={pick} />}
      />
      <Loaded page={page}>
        <AddVersions page={page} extras={extras} stems={stems} onExtras={setExtras} onStems={setStems} onRendered={rendered} />
        <FreshEars page={page} extras={extras} onOpen={openCheck} />
      </Loaded>
    </>
  )
}

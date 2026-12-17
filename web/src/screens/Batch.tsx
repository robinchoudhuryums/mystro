import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob, useResult } from '../api/jobs'
import type { BatchView, Job, MasterChoices } from '../api/types'
import { Button } from '../ui/Button'
import ui from '../ui/Fields.module.css'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'

const signed = (value: number) => `${value > 0 ? '+' : ''}${value.toFixed(1)}`
const LEVEL_LU = 0.15

function Result({ batch }: { batch: BatchView }) {
  const report = batch.report
  return (
    <>
      {report && (
        <div className={ui.tiles}>
          <div>
            <div className={ui.tileValue}>{report.loudness_spread_lu.toFixed(1)} LU</div>
            <div>between the quietest and loudest track</div>
          </div>
          <div>
            <div className={ui.tileValue}>{report.loudest_section_spread_lu.toFixed(1)} LU</div>
            <div className="muted">between their loudest sections</div>
          </div>
          <div>
            <div className={ui.tileValue}>{report.max_true_peak_dbtp.toFixed(1)} dBTP</div>
            <div className="muted">the highest true peak in the set</div>
          </div>
        </div>
      )}
      <Panel hero title={batch.name || 'The set'} status={`${batch.run_ids.length} mastered`}>
        {batch.stopped && (
          <p className={ui.flag}>
            This set was stopped after {batch.run_ids.length + batch.failures.length} of {batch.asked} tracks. What was finished is kept.
          </p>
        )}
        {report ? (
          <div className={ui.scroll}>
            <table className={ui.table} style={{ minWidth: 640 }}>
              <caption className="label">Loudness in LUFS, true peak in dBTP, range in LU</caption>
              <thead>
                <tr>
                  <th scope="col">Track</th>
                  <th scope="col">Loudness</th>
                  <th scope="col">Against the set</th>
                  <th scope="col">True peak</th>
                  <th scope="col">Range</th>
                  <th scope="col">Reference</th>
                </tr>
              </thead>
              <tbody>
                {report.tracks.map((track, index) => (
                  <tr key={track.run_id}>
                    <th scope="row">
                      <Link to={`/?run=${track.run_id}`}>
                        {index + 1}. {track.title}
                      </Link>
                    </th>
                    <td>{track.lufs_i.toFixed(1)}</td>
                    <td className={Math.abs(track.loudness_offset_lu) > LEVEL_LU ? ui.warn : undefined}>{signed(track.loudness_offset_lu)}</td>
                    <td>{track.true_peak_dbtp.toFixed(1)}</td>
                    <td>{track.lra.toFixed(1)}</td>
                    <td>{track.reference?.split('/').pop() ?? 'curve'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">Fewer than two tracks were mastered, so there is nothing to compare.</p>
        )}
        {batch.failures.map((failure) => (
          <p key={failure.file} role="alert" className={ui.flag}>
            {failure.file} was not mastered: {failure.error}
          </p>
        ))}
      </Panel>
      {report && (
        <Panel title="Where they differ">
          {report.flags.length === 0 && <p className="muted">Nothing stands out: the tracks sit together in level and tone.</p>}
          {report.flags.map((flag) => (
            <p key={flag.message} className={ui.flag}>
              {flag.message}
            </p>
          ))}
        </Panel>
      )}
    </>
  )
}

export function Batch() {
  const id = useId()
  const job = useJob<BatchView>()
  const [choices, setChoices] = useState<MasterChoices | null>(null)
  const [latest, setLatest] = useState<BatchView | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [name, setName] = useState('')
  const [picked, setPicked] = useState<string | null>(null)
  const [reference, setReference] = useState<Record<string, string>>({})

  useEffect(() => {
    const failed = (reason: unknown) => setProblem(message(reason))
    api.get<MasterChoices>('/api/master/choices').then(setChoices, failed)
    api.get<BatchView[]>('/api/batches').then((found) => setLatest(found[0] ?? null), failed)
  }, [])

  // A set that is stopped keeps the masters it finished, under a record of its own.
  useResult(job.job?.state === 'cancelled' ? job.job.id : null, () => {
    api.get<BatchView[]>('/api/batches').then(
      (found) => setLatest(found[0] ?? null),
      (reason: unknown) => setProblem(message(reason)),
    )
  })

  const genre = picked ?? choices?.default_genre ?? ''
  const current = choices?.genres.find((option) => option.name === genre)
  const usual = current?.references[0] ? (choices?.prefer_closest ? current.closest : current.references[0].spec) : ''
  const spec = reference[genre] ?? usual
  const shown = job.job?.result ?? latest
  const tracks = shown?.report?.tracks.length ?? 0

  const start = () => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    form.set('name', name)
    if (genre) form.set('genre', genre)
    form.set('reference', spec)
    job.start(() => api.post<Job<BatchView>>('/api/batches', form))
  }

  return (
    <>
      <ScreenHeader
        meta={shown ? [shown.name || 'A set', `${shown.run_ids.length} tracks`, choices ? `${choices.targets.lufs} LUFS` : ''].filter(Boolean) : ['No set yet']}
        title={tracks >= 2 ? `${tracks} tracks that sit together.` : 'Master a set.'}
        lede="Played as an album, Spotify applies one gain to the whole set, so the differences between tracks are what listeners hear."
      />
      {problem && <p role="alert">{problem}</p>}
      {shown && <Result batch={shown} />}
      <Panel title="Master a set" tone={shown ? 'plain' : 'empty'}>
        <div className={ui.grid}>
          <label htmlFor={`${id}-files`} className={ui.field}>
            <span className="label">The bounces: choose all of them at once</span>
            <input id={`${id}-files`} type="file" multiple accept=".wav,.aif,.aiff,.flac" onChange={(event) => setFiles(Array.from(event.target.files ?? []))} />
            {files.length > 0 && <span className="small muted">{files.map((file) => file.name).join(', ')}</span>}
          </label>
          <label className={ui.field}>
            <span className="label">Name of the set</span>
            <input type="text" value={name} placeholder="Night Drive EP" onChange={(event) => setName(event.target.value)} />
          </label>
          <label className={ui.field}>
            <span className="label">Genre</span>
            <select value={genre} onChange={(event) => setPicked(event.target.value)}>
              {choices?.genres.map((option) => (
                <option key={option.name}>{option.name}</option>
              ))}
            </select>
          </label>
          <label className={ui.field}>
            <span className="label">Match them to</span>
            <select value={spec} disabled={!current?.references.length} onChange={(event) => setReference({ ...reference, [genre]: event.target.value })}>
              {!current?.references.length && <option value="">No references in this genre yet</option>}
              {current?.references.map((option) => (
                <option key={option.spec} value={option.spec}>
                  {option.name}
                  {option.is_default ? ' (default)' : ''}
                </option>
              ))}
              {current && current.references.length > 0 && <option value={current.closest}>The closest reference to each track</option>}
            </select>
          </label>
        </div>
        <p className="small muted">Same genre, same target, same chains for every track. One bad file does not stop the rest.</p>
        <div className={ui.actions}>
          <Button variant="primary" disabled={job.busy || files.length < 2 || !spec} onClick={start}>
            Master the set
          </Button>
        </div>
        <Progress of={job} />
        {job.error && <p role="alert">{job.error}</p>}
      </Panel>
    </>
  )
}

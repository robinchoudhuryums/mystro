import { useState } from 'react'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { AnalysisPage, Job, LowEndView } from '../api/types'
import { clock } from '../player/levels'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import styles from './panels.module.css'

const IN_TUNE_CENTS = 15
const NOTES_SHOWN = 24

export function LowEnd({ page }: { page: AnalysisPage }) {
  const job = useJob<LowEndView>()
  const found = job.job?.result ?? page.low_end
  if (found === null) {
    return (
      <Panel title="Low end">
        <p className="muted">The bass was not followed for this run. Analyze the bounce again to measure it.</p>
      </Panel>
    )
  }
  const share = found.in_tune_share
  const status = share === null ? undefined : `${Math.round(share * 100)}% in tune`
  return (
    <Panel title="Bass tuning" status={status}>
      {found.notes.length === 0 && <p className="muted">No sustained bass notes were found in the {found.source}.</p>}
      <ul className={styles.notes}>
        {found.notes.slice(0, NOTES_SHOWN).map((note) => {
          const off = Math.abs(note.cents) > IN_TUNE_CENTS
          const outOfKey = note.in_key === false
          const verdict = off ? (note.cents > 0 ? 'sharp' : 'flat') : outOfKey ? 'out of key' : 'on pitch'
          return (
            <li key={note.start_s} className={off || outOfKey ? styles.off : undefined}>
              <span className={styles.name}>
                {note.note}
                {off && ` ${note.cents > 0 ? '+' : ''}${Math.round(note.cents)}`}
              </span>
              <span>
                {clock(note.start_s)}, {verdict}
              </span>
            </li>
          )
        })}
      </ul>
      {found.notes.length > NOTES_SHOWN && <p className="small muted">And {found.notes.length - NOTES_SHOWN} more notes.</p>}
      <div className={styles.lines}>
        {share !== null && (
          <p className="small">
            {Math.round(share * 100)}% of the bass, by time, is in tune{found.key ? ` and in ${found.key}` : ''}.
            Measured from the {found.source}.
          </p>
        )}
        {found.harmonics_db !== null && found.harmonic_hz !== null && (
          <p className="small">
            Its strongest harmonic above the small-speaker range is at {Math.round(found.harmonic_hz)} Hz,{' '}
            {Math.round(-found.harmonics_db)} dB under the fundamental. The further under, the more the bass thins out
            on a phone.
          </p>
        )}
        {found.clash ? (
          <p className="small">
            On {found.clash.clashing} of {found.clash.hits} kick hits the bass is close to the kick's level between 40
            and 120 Hz (strongest overlap {Math.round(found.clash.low_hz)} to {Math.round(found.clash.high_hz)} Hz).
          </p>
        ) : (
          <p className="small muted">Whether the kick and the bass fight each other needs drum and bass stems.</p>
        )}
      </div>
      <div>
        <Button disabled={job.busy} onClick={() => job.start(() => api.post<Job<LowEndView>>(`/api/runs/${page.run.id}/low-end`))}>
          Measure again, with stems if there are any
        </Button>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </Panel>
  )
}

const TONE: Record<string, string> = { hook: styles.hook, verse: styles.verse }

function Corrections({ page }: { page: AnalysisPage }) {
  const [markers, setMarkers] = useState(page.markers)
  const [key, setKey] = useState(page.key_by_hand ?? page.key ?? '')
  const [said, setSaid] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const save = (what: 'sections' | 'key', body: object) => {
    setSaid(null)
    setError(null)
    api
      .put<{ message: string }>(`/api/runs/${page.run.id}/${what}`, body)
      .then((saved) => setSaid(saved.message))
      .catch((reason: unknown) => setError(message(reason)))
  }

  return (
    <details className={styles.corrections}>
      <summary>Fix the sections or the key</summary>
      <label className={styles.field}>
        <span className="label">Sections: start in seconds, then the kind</span>
        <textarea rows={3} value={markers} onChange={(event) => setMarkers(event.target.value)} />
        <span className="small muted">For example: 0 intro, 6.5 verse, 20 hook. Leave it empty to detect them again.</span>
      </label>
      <div>
        <Button onClick={() => save('sections', { text: markers })}>Save the sections</Button>
      </div>
      <label className={styles.field}>
        <span className="label">Key</span>
        <input type="text" value={key} onChange={(event) => setKey(event.target.value)} />
        <span className="small muted">For example: F minor. Leave it empty to detect it again.</span>
      </label>
      <div>
        <Button onClick={() => save('key', { key })}>Save the key</Button>
      </div>
      {said && <p role="status" className="small">{said}</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

export function Song({ page }: { page: AnalysisPage }) {
  const sure = page.key_confidence === null ? null : Math.round(page.key_confidence * 100)
  const lift = page.hook_lift_lu
  return (
    <Panel title="Song" status={page.sections_source === 'manual' ? 'Sections set by hand' : undefined}>
      <div className={styles.tiles}>
        <div>
          <div className="label">Key{page.key_by_hand ? ', set by hand' : sure !== null ? `, ${sure}% sure` : ''}</div>
          <div className={styles.tileValue}>{page.key_by_hand ?? page.key ?? 'Not found'}</div>
        </div>
        <div>
          <div className="label">Tempo</div>
          <div className={styles.tileValue}>{page.tempo_bpm ? `${Math.round(page.tempo_bpm)} BPM` : 'Not found'}</div>
        </div>
      </div>
      {page.sections.length > 0 && (
        <table className={styles.sections}>
          <caption className="label">Loudness of each section, in LUFS</caption>
          <tbody>
            {page.sections.map((part) => (
              <tr key={part.start_s} className={TONE[part.kind] ?? styles.other}>
                <th scope="row">{part.label}</th>
                <td>{clock(part.start_s)}</td>
                <td>{part.lufs.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {lift !== null && (
        <p className="small muted">The hook is {lift.toFixed(1)} LU {lift >= 0 ? 'over' : 'under'} the verse.</p>
      )}
      <Corrections key={page.run.id} page={page} />
    </Panel>
  )
}

export function Dynamics({ page }: { page: AnalysisPage }) {
  const series = page.short_term_lufs.master ?? page.short_term_lufs.mix ?? []
  const which = page.short_term_lufs.master ? 'master' : 'mix'
  const finite = series.filter((value) => Number.isFinite(value) && value > -70)
  const low = Math.min(...finite)
  const high = Math.max(...finite)
  return (
    <Panel title="Loudness and width">
      {finite.length > 1 && (
        <>
          <div
            role="img"
            aria-label={`Short-term loudness of the ${which} through the song, from ${low.toFixed(1)} to ${high.toFixed(1)} LUFS`}
            className={styles.bars}
          >
            {series.map((value, index) => (
              <span key={index} style={{ height: `${Math.max(4, ((value - low) / Math.max(1, high - low)) * 100)}%` }} />
            ))}
          </div>
          <p className="small muted">
            Short-term loudness of the {which} from start to end: {low.toFixed(1)} to {high.toFixed(1)} LUFS.
          </p>
        </>
      )}
      <table className={styles.stereo}>
        <caption className="label">Stereo</caption>
        <thead>
          <tr>
            <th scope="col" />
            <th scope="col">Correlation</th>
            <th scope="col">Side vs mid</th>
            <th scope="col">Below 120 Hz</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(page.stereo).map(([role, stereo]) => (
            <tr key={role}>
              <th scope="row">{role}</th>
              <td>{stereo.correlation.toFixed(2)}</td>
              <td>{stereo.side_mid_db.toFixed(1)} dB</td>
              <td>{stereo.low_mono_corr.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">Correlation near 1 is mono-safe; below 120 Hz it should stay close to 1.</p>
    </Panel>
  )
}

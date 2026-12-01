import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { Job, MixChoices, SectionRatio, StoredMixView, VocalMixView } from '../api/types'
import { remember } from '../run/currentRun'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import { VocalTabs } from '../vocal/Tabs'
import styles from './Vocal.module.css'
import mix from './VocalMix.module.css'

const SCALE = { low: -8, high: 8 }
const signed = (value: number) => `${value > 0 ? '+' : ''}${value.toFixed(1)}`
const spot = (lu: number) => `${((Math.min(SCALE.high, Math.max(SCALE.low, lu)) - SCALE.low) / (SCALE.high - SCALE.low)) * 100}%`

function Sections({ result }: { result: VocalMixView }) {
  const sung = result.sections.filter((part): part is SectionRatio & { before_db: number; after_db: number } => part.before_db !== null && part.after_db !== null)
  return (
    <Panel hero title="The vocal against the beat, section by section" status={`Target ${signed(result.target_db)} LU`}>
      <div className={mix.legend}>
        <span>
          <i className={mix.before} />
          As sung
        </span>
        <span>
          <i className={mix.after} />
          After riding
        </span>
      </div>
      <ul className={mix.sections}>
        {sung.map((part) => (
          <li key={part.start_s}>
            <span className={mix.label}>{part.label}</span>
            <span
              role="img"
              aria-label={`${part.label}: ${signed(part.before_db)} LU as sung, ${signed(part.after_db)} after riding`}
              className={mix.track}
            >
              <i className={mix.target} style={{ left: spot(result.target_db) }} />
              <i className={mix.before} style={{ left: spot(part.before_db) }} />
              <i className={mix.after} style={{ left: spot(part.after_db) }} />
            </span>
            <span className="mono small">
              {signed(part.before_db)} to {signed(part.after_db)}
              {part.limited ? ', at the limit' : ''}
            </span>
          </li>
        ))}
      </ul>
      <p className="small muted">
        The scale runs from {SCALE.low} to +{SCALE.high} LU. The fader moved {signed(result.fader_db)} dB, then the
        rider worked between {signed(result.ride_range_db[0])} and {signed(result.ride_range_db[1])} dB around it. The
        target came from {result.target_source}.
      </p>
    </Panel>
  )
}

function Chain({ result }: { result: VocalMixView }) {
  const cuts = result.corrective_cuts
  const steps: [string, string][] = [
    ['Level', `Brought ${signed(result.input_trim_db)} dB to the chain's working level`],
    ['Resonance cuts', cuts.length ? cuts.map((cut) => `${Math.abs(cut.gain_db ?? 0).toFixed(1)} dB at ${Math.round(cut.freq_hz ?? 0)} Hz`).join(', ') : 'None needed'],
    ['De-esser', result.deess.events ? `${result.deess.events} moments, ${Math.abs(result.deess.mean_reduction_db ?? 0).toFixed(1)} dB on average` : 'Nothing to tame'],
    ['Rider', `Fader ${signed(result.fader_db)} dB, then section by section`],
    ['Delay', result.delay_ms ? `${Math.round(result.delay_ms)} ms${result.tempo_bpm ? ` at ${Math.round(result.tempo_bpm)} BPM` : ''}` : 'Off'],
    ['In the beat', result.carve.depth_db ? `${Math.abs(result.carve.mean_dip_db ?? 0).toFixed(1)} dB dipped under the vocal on average, of up to ${result.carve.depth_db.toFixed(1)}` : 'Left as it was'],
  ]
  return (
    <Panel title="What the chain did">
      <ol className={mix.steps}>
        {steps.map(([name, what], index) => (
          <li key={name}>
            <span className={styles.strong}>
              {index + 1}. {name}
            </span>
            <span className="small muted">{what}</span>
          </li>
        ))}
      </ol>
      {result.flags.map((flag) => (
        <p key={flag.code + flag.message} className="small">
          {flag.message}
        </p>
      ))}
    </Panel>
  )
}

function Result({ result }: { result: VocalMixView }) {
  useEffect(() => remember(result.run_id), [result.run_id])
  return (
    <>
      <Sections result={result} />
      <Chain result={result} />
      <Panel title="Result" tone="accent" status={result.mastered ? 'Mixed and mastered' : 'Mixed, not mastered'}>
        {!result.mastered && <p className="small">There is no reference or curve for this genre, so the mix was measured but not mastered.</p>}
        {result.preview_quality && <p className="small">Made with a separated vocal: preview quality.</p>}
        <div className={styles.actions}>
          <Link to={`/compare?run=${result.run_id}`} className={mix.primary}>
            Listen and compare
          </Link>
          <Link to={`/analyze?run=${result.run_id}`} className={styles.link}>
            See the analysis, or ask for mix notes
          </Link>
        </div>
        <ul className={mix.files}>
          {result.files.map((file) => (
            <li key={file.name}>
              <span>{file.label}</span>
              <a href={file.url} download className={styles.link}>
                Save a copy
              </a>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  )
}

/**
 * Mixes made before, with the files each wrote for Logic. A mix job's result is only held
 * by the screen while it stays open; this is where the files are found again.
 */
function Earlier({ mixes }: { mixes: StoredMixView[] }) {
  if (mixes.length === 0) return null
  return (
    <Panel title="Mixes already made" status={`${mixes.length}`}>
      <ul className={mix.earlier}>
        {mixes.map((made) => (
          <li key={made.id}>
            <div className={styles.strong}>{made.title}</div>
            <div className="small muted">
              {made.created_at ? new Date(made.created_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : 'Its run is gone'}
              , {made.chain} chain, vocal {signed(made.final_ratio_db ?? made.target_db)} LU against the beat
              {made.mastered ? '' : ', not mastered'}
            </div>
            {made.run_id && (
              <div className={styles.actions}>
                <Link to={`/compare?run=${made.run_id}`} className={styles.link}>
                  Listen and compare
                </Link>
                <Link to={`/analyze?run=${made.run_id}`} className={styles.link}>
                  See the analysis
                </Link>
              </div>
            )}
            <ul className={mix.files}>
              {made.files.map((file) => (
                <li key={file.name}>
                  <span>{file.label}</span>
                  <a href={file.url} download className={styles.link}>
                    Save a copy
                  </a>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

export function VocalMix() {
  const id = useId()
  const job = useJob<VocalMixView>()
  const [choices, setChoices] = useState<MixChoices | null>(null)
  const [vocal, setVocal] = useState<File | null>(null)
  const [tuned, setTuned] = useState('')
  const [beat, setBeat] = useState<File | null>(null)
  const [adlibs, setAdlibs] = useState<File[]>([])
  const [title, setTitle] = useState('')
  const [genre, setGenre] = useState('')
  const [chain, setChain] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [target, setTarget] = useState<number | null>(null)
  const [placement, setPlacement] = useState('tucked')
  const [ride, setRide] = useState(6)
  const [dip, setDip] = useState(3)
  const [duck, setDuck] = useState(0)
  const [byCurve, setByCurve] = useState(false)

  useEffect(() => {
    api.get<MixChoices>('/api/vocal/mix/choices').then(setChoices, (reason: unknown) => setProblem(message(reason)))
  }, [])

  const usual = choices ? (choices.genre_targets_db[genre] ?? choices.default_target_db) : -3
  const level = target ?? usual
  const chosen = chain ?? choices?.default_chain ?? ''
  const result = job.job?.result ?? null
  const [earlier, setEarlier] = useState<StoredMixView[]>([])
  const made = result?.id

  useEffect(() => {
    let current = true
    api.get<StoredMixView[]>('/api/vocal/mixes').then(
      (found) => current && setEarlier(found),
      (reason: unknown) => current && setProblem(message(reason)),
    )
    return () => {
      current = false
    }
  }, [made])

  const start = () => {
    const form = new FormData()
    if (vocal) form.set('vocal', vocal)
    else form.set('tuned', tuned)
    if (beat) form.set('instrumental', beat)
    adlibs.forEach((file) => form.append('adlibs', file))
    if (title.trim()) form.set('title', title.trim())
    if (genre) form.set('genre', genre)
    form.set('chain', chosen)
    if (target !== null) form.set('target_db', String(target))
    form.set('adlib_preset', placement)
    form.set('max_ride_db', String(ride))
    form.set('carve_db', String(dip))
    form.set('duck_db', String(duck))
    form.set('by_curve', String(byCurve))
    job.start(() => api.post<Job<VocalMixView>>('/api/vocal/mix', form))
  }

  return (
    <>
      <ScreenHeader
        meta={['Dry vocal + beat', chosen ? `${chosen} chain` : 'Loading', `${signed(level)} LU`]}
        title="Vocal plus beat, in one go."
        lede="A fast way from a rough to a release candidate. The creative decisions stay yours, and the processed vocal and beat come back as separate files for Logic."
        actions={<VocalTabs />}
      />
      {problem && <p role="alert">{problem}</p>}
      <div className={styles.columns}>
        <Panel title="What goes in">
          <label htmlFor={`${id}-vocal`} className={styles.field}>
            <span className="label">Lead vocal, dry</span>
            <input
              id={`${id}-vocal`}
              type="file"
              accept=".wav,.aif,.aiff,.flac"
              onChange={(event) => {
                setVocal(event.target.files?.[0] ?? null)
                setTuned('')
              }}
            />
          </label>
          {choices && choices.tuned.length > 0 && (
            <label className={styles.field}>
              <span className="label">Or one you tuned here</span>
              <select
                value={vocal ? '' : tuned}
                onChange={(event) => {
                  setTuned(event.target.value)
                  setVocal(null)
                }}
              >
                <option value="">Choose one</option>
                {choices.tuned.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label htmlFor={`${id}-beat`} className={styles.field}>
            <span className="label">Instrumental, bounced from the same start</span>
            <input id={`${id}-beat`} type="file" accept=".wav,.aif,.aiff,.flac" onChange={(event) => setBeat(event.target.files?.[0] ?? null)} />
          </label>
          <label htmlFor={`${id}-adlibs`} className={styles.field}>
            <span className="label">Ad-libs or backing vocals, if any</span>
            <input id={`${id}-adlibs`} type="file" multiple accept=".wav,.aif,.aiff,.flac" onChange={(event) => setAdlibs(Array.from(event.target.files ?? []))} />
          </label>
          <label className={styles.field}>
            <span className="label">Track title</span>
            <input type="text" value={title} placeholder="Taken from the beat's file name if left empty" onChange={(event) => setTitle(event.target.value)} />
          </label>
          <label className={styles.field}>
            <span className="label">Genre</span>
            <select value={genre} onChange={(event) => setGenre(event.target.value)}>
              <option value="">Not set</option>
              {choices?.genres.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <fieldset className={styles.styles}>
            <legend className="label">Vocal chain</legend>
            {choices?.chains.map((option) => (
              <label key={option.name} className={option.name === chosen ? styles.styleOn : styles.style}>
                <input type="radio" name="chain" checked={option.name === chosen} onChange={() => setChain(option.name)} />
                <span>
                  <span className={styles.strong}>{option.name}</span>
                  <span className="small">{option.description}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <label className={styles.field}>
            <span className={styles.slider}>
              <span className="label">Vocal against the beat</span>
              <span className="mono">{signed(level)} LU</span>
            </span>
            <input type="range" min={-8} max={4} step={0.5} value={level} onChange={(event) => setTarget(Number(event.target.value))} />
            <span className="small muted">
              {target === null ? `The usual place${genre ? ` for ${genre}` : ''}.` : 'Set by hand.'} Higher puts the vocal further forward.
            </span>
          </label>
          <details className={styles.more}>
            <summary>More: rider range, room in the beat, ad-libs</summary>
            <label className={styles.field}>
              <span className={styles.slider}>
                <span className="label">How far the rider may move</span>
                <span className="mono">{ride.toFixed(1)} dB</span>
              </span>
              <input type="range" min={0} max={12} step={0.5} value={ride} onChange={(event) => setRide(Number(event.target.value))} />
              <span className="small muted">Either side of the fader. A section that needs more is left short and says so.</span>
            </label>
            <label className={styles.field}>
              <span className={styles.slider}>
                <span className="label">Dip in the beat under the vocal</span>
                <span className="mono">{dip.toFixed(1)} dB</span>
              </span>
              <input type="range" min={0} max={6} step={0.5} value={dip} onChange={(event) => setDip(Number(event.target.value))} />
              <span className="small muted">Between 1 and 4 kHz, only while the vocal is singing. 0 leaves the beat alone.</span>
            </label>
            <label className={styles.field}>
              <span className={styles.slider}>
                <span className="label">Duck the whole beat in the hooks</span>
                <span className="mono">{duck.toFixed(1)} dB</span>
              </span>
              <input type="range" min={0} max={6} step={0.5} value={duck} onChange={(event) => setDuck(Number(event.target.value))} />
            </label>
            <label className={styles.field}>
              <span className="label">Where ad-libs sit</span>
              <select value={placement} onChange={(event) => setPlacement(event.target.value)}>
                {(choices?.adlib_presets ?? ['tucked']).map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <label className={styles.check}>
              <input type="checkbox" checked={byCurve} onChange={(event) => setByCurve(event.target.checked)} />
              Master toward the genre's curve, not a reference
            </label>
          </details>
          <div className={styles.actions}>
            <Button variant="primary" disabled={job.busy || !beat || (!vocal && !tuned)} onClick={start}>
              Mix and master
            </Button>
          </div>
          {job.busy && <Progress job={job.job} />}
          {job.error && <p role="alert">{job.error}</p>}
        </Panel>
        <div className={styles.main}>
          {result ? (
            <Result result={result} />
          ) : (
            <Panel hero tone="empty" title="Nothing mixed yet">
              <p className="muted">
                Choose a dry lead vocal and its instrumental. The vocal is cleaned, levelled and ridden so it holds one
                place against the beat, room is made for it in the beat, and the mix is mastered as a new run.
              </p>
            </Panel>
          )}
          <Earlier mixes={earlier.filter((found) => found.id !== made)} />
        </div>
      </div>
    </>
  )
}

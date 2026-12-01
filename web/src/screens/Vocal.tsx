import { useCallback, useEffect, useId, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob, useResult } from '../api/jobs'
import type { BenchmarkRow, Job, NoteEdits, PitchReportView, TunedView, TuningPresetView, VocalOverview, VocalPage } from '../api/types'
import { PlayerPanel } from '../player/PlayerPanel'
import { usePlayer } from '../player/usePlayer'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import { NoteEditor } from '../vocal/NoteEditor'
import { VocalTabs } from '../vocal/Tabs'
import styles from './Vocal.module.css'

const KEY = 'masterbench.vocal'
const percent = (share: number | null | undefined) => (share === null || share === undefined ? 'n/a' : `${Math.round(share * 100)}%`)

function remembered(): string | null {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

interface OpenProps {
  overview: VocalOverview
  sourceId: string | null
  onOpen: (sourceId: string) => void
}

function Source({ overview, sourceId, onOpen }: OpenProps) {
  const id = useId()
  const job = useJob<{ source_id: string }>()
  const [file, setFile] = useState<File | null>(null)
  const [fullMix, setFullMix] = useState(false)
  const [title, setTitle] = useState('')
  // Once per vocal brought in: afterwards the picker, not this job, says which vocal is open.
  useResult(job.job?.result, (result) => onOpen(result.source_id))

  const open = (form: FormData) => job.start(() => api.post<Job<{ source_id: string }>>('/api/vocal/open', form))
  const bring = () => {
    const form = new FormData()
    if (file) form.set('file', file)
    if (title.trim()) form.set('title', title.trim())
    form.set('full_mix', String(fullMix))
    open(form)
  }
  const pick = (value: string) => {
    if (value.startsWith('stems:')) {
      const form = new FormData()
      form.set('stems_track', value.slice(6))
      open(form)
    } else if (value) onOpen(value)
  }

  return (
    <>
      {(overview.sources.length > 0 || overview.stems.length > 0) && (
        <label className={styles.field}>
          <span className="label">The vocal</span>
          <select value={sourceId ?? ''} onChange={(event) => pick(event.target.value)}>
            <option value="">Choose one</option>
            {overview.sources.map((source) => (
              <option key={source.id} value={source.id}>
                {source.title}: {source.label}
              </option>
            ))}
            {overview.stems.map((stem) => (
              <option key={stem.track} value={`stems:${stem.track}`}>
                {stem.track}: {stem.label}
              </option>
            ))}
          </select>
        </label>
      )}
      <details className={styles.more} open={overview.sources.length === 0}>
        <summary>Bring in a new vocal</summary>
        <label htmlFor={`${id}-file`} className={styles.field}>
          <span className="label">A dry vocal from Logic</span>
          <input id={`${id}-file`} type="file" accept=".wav,.aif,.aiff,.flac" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        <label className={styles.check}>
          <input type="checkbox" checked={fullMix} onChange={(event) => setFullMix(event.target.checked)} />
          This is a full mix: take the vocal out first (slow, and preview quality)
        </label>
        <label className={styles.field}>
          <span className="label">Track it belongs to</span>
          <input type="text" value={title} placeholder="Taken from the file name if left empty" onChange={(event) => setTitle(event.target.value)} />
        </label>
        <div>
          <Button disabled={job.busy || !file} onClick={bring}>
            Bring it in
          </Button>
        </div>
      </details>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
    </>
  )
}

interface ControlsProps {
  page: VocalPage
  presets: TuningPresetView[]
  engines: string[]
  scales: string[]
  startPreset: string
  choices: Choices
  onChoose: (change: Partial<Choices>) => void
  onReport: (report: PitchReportView) => void
  onTuned: (version: TunedView) => void
}

/**
 * What has been set for a vocal. It is kept above the part of the screen that is rebuilt
 * after every check and every tune, so neither puts the form back to its defaults: the
 * next Tune has to use the style and the scale that are on screen.
 */
interface Choices {
  /** Null until the field is touched; it then shows the key the report was measured in. */
  key: string | null
  /** Null for the default style. */
  preset: string | null
  scale: string
  only: string
  changed: Partial<TuningPresetView['settings']>
  advanced: boolean
  benchmark: BenchmarkRow[] | null
}

const UNTOUCHED: Choices = { key: null, preset: null, scale: '', only: '', changed: {}, advanced: false, benchmark: null }

function Controls({ page, presets, engines, scales, startPreset, choices, onChoose, onReport, onTuned }: ControlsProps) {
  const report = useJob<PitchReportView>()
  const tune = useJob<TunedView>()
  const key = choices.key ?? page.report?.key ?? ''
  const preset = choices.preset ?? startPreset
  const { scale, only, changed } = choices
  const base = presets.find((option) => option.name === preset)?.settings
  const settings = base ? { ...base, ...changed } : null
  const checked = report.job?.result
  const tuned = tune.job?.result
  const busy = report.busy || tune.busy
  const url = `/api/vocal/sources/${page.source.id}`

  useEffect(() => {
    if (checked) onReport(checked)
  }, [checked, onReport])
  useEffect(() => {
    if (tuned) onTuned(tuned)
  }, [tuned, onTuned])

  const set = (change: Partial<TuningPresetView['settings']>) => onChoose({ changed: { ...changed, ...change } })
  // What the notes are measured against and tuned to: the key, another scale on its tonic, or a hand-picked set.
  const against = { key: key.trim() || null, scale: scale || null, custom_notes: only.split(/[\s,]+/).filter(Boolean) }

  return (
    <>
      <label className={styles.field}>
        <span className="label">Key</span>
        <input type="text" value={key} placeholder="From the track, or guessed from the notes" onChange={(event) => onChoose({ key: event.target.value })} />
        {page.report && <span className="small muted">Now measured in {page.report.key} ({page.report.key_source}).</span>}
      </label>
      <fieldset className={styles.styles}>
        <legend className="label">Style</legend>
        {presets.map((option) => (
          <label key={option.name} className={option.name === preset ? styles.styleOn : styles.style}>
            <input
              type="radio"
              name="style"
              checked={option.name === preset}
              onChange={() => onChoose({ preset: option.name, changed: {} })}
            />
            <span>
              <span className={styles.strong}>{option.name}</span>
              <span className="small">{option.description}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {settings && (
        <>
          <label className={styles.field}>
            <span className={styles.slider}>
              <span className="label">Amount</span>
              <span className="mono">{Math.round(settings.amount * 100)}%</span>
            </span>
            <input type="range" min={0} max={100} value={Math.round(settings.amount * 100)} onChange={(event) => set({ amount: Number(event.target.value) / 100 })} />
          </label>
          <details className={styles.more} open={choices.advanced} onToggle={(event) => onChoose({ advanced: event.currentTarget.open })}>
            <summary>Advanced: scale, retune speed, humanize, engine</summary>
            <label className={styles.field}>
              <span className="label">Scale</span>
              <select value={scale} onChange={(event) => onChoose({ scale: event.target.value })}>
                <option value="">The one the key names</option>
                {scales.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <label className={styles.field}>
              <span className="label">Or only these notes</span>
              <input type="text" value={only} placeholder="F G# A# C D#" onChange={(event) => onChoose({ only: event.target.value })} />
              <span className="small muted">Leave it empty to use the scale. Check the pitch again after changing either.</span>
            </label>
            <label className={styles.field}>
              <span className={styles.slider}>
                <span className="label">Retune speed</span>
                <span className="mono">{Math.round(settings.retune_ms)} ms</span>
              </span>
              <input type="range" min={0} max={400} step={5} value={settings.retune_ms} onChange={(event) => set({ retune_ms: Number(event.target.value) })} />
            </label>
            <label className={styles.field}>
              <span className={styles.slider}>
                <span className="label">Humanize</span>
                <span className="mono">{Math.round(settings.humanize * 100)}%</span>
              </span>
              <input type="range" min={0} max={100} value={Math.round(settings.humanize * 100)} onChange={(event) => set({ humanize: Number(event.target.value) / 100 })} />
              <span className="small muted">At 100% each note moves as a whole and keeps its vibrato and slides.</span>
            </label>
            <label className={styles.field}>
              <span className="label">Engine</span>
              <select value={settings.engine} onChange={(event) => set({ engine: event.target.value })}>
                {engines.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <label className={styles.check}>
              <input type="checkbox" checked={settings.note_hold} onChange={(event) => set({ note_hold: event.target.checked })} />
              Hold each note through its slide (one step per slide)
            </label>
          </details>
        </>
      )}
      <div className={styles.actions}>
        <Button disabled={busy} onClick={() => report.start(() => api.post<Job<PitchReportView>>(`${url}/report`, against))}>
          Check pitch
        </Button>
        <Button
          variant="primary"
          disabled={busy}
          onClick={() => tune.start(() => api.post<Job<TunedView>>(`${url}/tune`, { preset, ...changed, ...against }))}
        >
          Tune
        </Button>
      </div>
      <p className="small muted">Checking changes nothing. Tuning writes a new file with the same length and start.</p>
      {busy && <Progress job={report.busy ? report.job : tune.job} />}
      {(report.error ?? tune.error) && <p role="alert">{report.error ?? tune.error}</p>}
    </>
  )
}

function Benchmark({ page, kept, onDone }: { page: VocalPage; kept: BenchmarkRow[] | null; onDone: (rows: BenchmarkRow[]) => void }) {
  const job = useJob<{ rows: BenchmarkRow[] }>()
  const rows = job.job?.result?.rows ?? kept
  // The versions it made are on disk; the page has to be read again for the player to have them.
  useResult(job.job?.result, (result) => onDone(result.rows))
  return (
    <>
      <div>
        <Button disabled={job.busy} onClick={() => job.start(() => api.post<Job<{ rows: BenchmarkRow[] }>>(`/api/vocal/sources/${page.source.id}/benchmark`, {}))}>
          Tune with both engines, to compare blind
        </Button>
      </div>
      {job.busy && <Progress job={job.job} />}
      {job.error && <p role="alert">{job.error}</p>}
      {rows && (
        <table className={styles.table}>
          <caption className="label">What can be measured; your ears decide the rest</caption>
          <thead>
            <tr>
              <th scope="col">Style</th>
              <th scope="col">Engine</th>
              <th scope="col">In tune</th>
              <th scope="col">Vibrato kept</th>
              <th scope="col">Tone change</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.tuned_id}>
                <th scope="row">{row.preset}</th>
                <td>{row.engine}</td>
                <td>{percent(row.in_tune_share)}</td>
                <td>{percent(row.vibrato_kept)}</td>
                <td>{row.timbre_change_db.toFixed(1)} dB</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

function Outside({ page, onAdded }: { page: VocalPage; onAdded: () => void }) {
  const id = useId()
  const [file, setFile] = useState<File | null>(null)
  const [label, setLabel] = useState('')
  const [error, setError] = useState<string | null>(null)

  const add = () => {
    const form = new FormData()
    if (file) form.set('file', file)
    form.set('label', label)
    setError(null)
    api.post(`/api/vocal/sources/${page.source.id}/external`, form).then(onAdded, (reason: unknown) => setError(message(reason)))
  }

  return (
    <details className={styles.more}>
      <summary>Add a version tuned elsewhere, to compare blind</summary>
      <label htmlFor={`${id}-outside`} className={styles.field}>
        <span className="label">The same vocal, tuned in Waves or Flex Pitch</span>
        <input id={`${id}-outside`} type="file" accept=".wav,.aif,.aiff,.flac" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </label>
      <label className={styles.field}>
        <span className="label">What made it</span>
        <input type="text" value={label} placeholder="Waves Tune" onChange={(event) => setLabel(event.target.value)} />
        <span className="small muted">It has to be the same length and start as the original, bounced from the same point.</span>
      </label>
      <div>
        <Button disabled={!file || !label.trim()} onClick={add}>
          Add it to the player
        </Button>
      </div>
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

interface ListenProps {
  page: VocalPage
  benchmark: BenchmarkRow[] | null
  onBenchmark: (rows: BenchmarkRow[]) => void
  onChanged: () => void
}

function Listen({ page, benchmark, onBenchmark, onChanged }: ListenProps) {
  const latest = page.tuned[0]
  const selected = latest ? (latest.preview_url ? `preview_${latest.id}` : `tuned_${latest.id}`) : 'original'
  const { player, state } = usePlayer(page.sources, selected)
  return (
    <Panel title="Listen" status="Same length and start as the original">
      <PlayerPanel player={player} state={state} track={page.source.track} sections={[]} layout={page.sources.length > 3 ? 'list' : 'row'} />
      <Benchmark page={page} kept={benchmark} onDone={onBenchmark} />
      <Outside page={page} onAdded={onChanged} />
      <div>
        <Link to="/vocal/mix" className={styles.link}>
          Mix it into the beat
        </Link>
      </div>
    </Panel>
  )
}

interface LoadedProps {
  page: VocalPage
  overview: VocalOverview
  choices: Choices
  onChoose: (change: Partial<Choices>) => void
  onChanged: () => void
}

function Loaded({ page, overview, choices, onChoose, onChanged }: LoadedProps) {
  const [edits, setEdits] = useState<NoteEdits>(page.edits)
  const [error, setError] = useState<string | null>(null)
  const latest = page.tuned[0]

  const change = (next: NoteEdits) => {
    setEdits(next)
    setError(null)
    api.put(`/api/vocal/sources/${page.source.id}/edits`, { edits: next }).catch((reason: unknown) => setError(message(reason)))
  }

  return (
    <div className={styles.columns}>
      <Panel title="The vocal">
        <div className={styles.file}>
          <div className={styles.strong}>{page.source.label}</div>
          <div className="small muted">
            {page.source.title}, {page.source.kind === 'separated' ? 'separated from a mix' : page.source.kind === 'stem' ? 'a stem' : 'a dry vocal'}
          </div>
        </div>
        <Controls page={page} presets={overview.presets} engines={overview.engines} scales={overview.scales} startPreset={overview.default_preset} choices={choices} onChoose={onChoose} onReport={onChanged} onTuned={onChanged} />
      </Panel>
      <div className={styles.main}>
        {latest && (
          <div className={styles.tiles}>
            <div className={styles.tileOn}>
              <div className={styles.tileValue}>
                {percent(latest.before.in_tune_share)} to {percent(latest.after.in_tune_share)}
              </div>
              <div className="small">of the time within 20 cents</div>
            </div>
            <div>
              <div className={styles.tileValue}>
                {latest.corrected} of {latest.notes}
              </div>
              <div className="small muted">notes tuned; the rest were fine or left alone</div>
            </div>
            <div>
              <div className={styles.tileValue}>{Math.round(latest.largest_cents)} cents</div>
              <div className="small muted">the largest move</div>
            </div>
          </div>
        )}
        <Panel hero title="Notes" status={page.report ? `${page.report.notes.length} notes in ${page.report.scale}` : 'Not checked yet'}>
          {page.report ? (
            <>
              <p className="small muted">
                Thin line: where it was sung. Bar: where it goes. Click a note to leave it alone, drag it or use the
                arrow keys to send it elsewhere. Edits are used by the next tune.
              </p>
              <NoteEditor report={page.report} edits={edits} onChange={change} />
              {page.report.flags.map((flag) => (
                <p key={flag.code + flag.message} className="small">
                  {flag.message}
                </p>
              ))}
              {error && <p role="alert">{error}</p>}
            </>
          ) : (
            <p className="muted">Check the pitch to see the notes that were sung and where tuning would send them.</p>
          )}
        </Panel>
        <Listen
          key={page.sources.map((source) => source.id).join()}
          page={page}
          benchmark={choices.benchmark}
          onBenchmark={(rows) => {
            onChoose({ benchmark: rows })
            onChanged()
          }}
          onChanged={onChanged}
        />
      </div>
    </div>
  )
}

export function Vocal() {
  const [params, setParams] = useSearchParams()
  const [overview, setOverview] = useState<VocalOverview | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [version, setVersion] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; page: VocalPage | null; error: string | null } | null>(null)
  const sourceId = params.get('vocal') ?? remembered()
  const key = `${sourceId}|${version}`

  useEffect(() => {
    let current = true
    api.get<VocalOverview>('/api/vocal').then(
      (found) => current && setOverview(found),
      (reason: unknown) => current && setProblem(message(reason)),
    )
    return () => {
      current = false
    }
  }, [version])

  useEffect(() => {
    if (!sourceId) return
    let current = true
    api.get<VocalPage>(`/api/vocal/sources/${sourceId}`).then(
      (page) => current && setLoaded({ key, page, error: null }),
      (reason: unknown) => current && setLoaded({ key, page: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
    // `key` stands for everything the request depends on.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const open = useCallback(
    (id: string) => {
      try {
        localStorage.setItem(KEY, id)
      } catch {
        // Without storage the vocal has to be chosen again next time.
      }
      setParams({ vocal: id })
      setVersion((count) => count + 1)
    },
    [setParams],
  )
  const refresh = useCallback(() => setVersion((count) => count + 1), [])
  const [kept, setKept] = useState<{ of: string | null; choices: Choices }>({ of: null, choices: UNTOUCHED })
  const choices = kept.of === sourceId ? kept.choices : UNTOUCHED
  const choose = useCallback(
    (change: Partial<Choices>) =>
      setKept((was) => ({ of: sourceId, choices: { ...(was.of === sourceId ? was.choices : UNTOUCHED), ...change } })),
    [sourceId],
  )

  const page = sourceId && loaded?.page?.source.id === sourceId ? loaded.page : null
  const report = page?.report
  const meta = page
    ? [page.source.title, report?.key, report ? `${report.notes.length} notes` : 'Not checked yet'].filter((fact): fact is string => Boolean(fact))
    : ['No vocal chosen']
  return (
    <>
      <ScreenHeader
        meta={meta}
        title="Tune the lead."
        lede="Checking the pitch changes nothing. Tuning writes a new file with the same length and start, ready to drag back into Logic."
        actions={<VocalTabs />}
      />
      {!overview && problem && <p role="alert">{problem}</p>}
      {overview && (
        <Panel title="Which vocal" tone={page ? 'plain' : 'empty'}>
          <Source overview={overview} sourceId={page?.source.id ?? null} onOpen={open} />
          {sourceId && loaded?.key === key && loaded.error && <p role="alert">{loaded.error}</p>}
        </Panel>
      )}
      {page && overview && <Loaded key={`${page.source.id}-${page.tuned.length}-${report?.key}`} page={page} overview={overview} choices={choices} onChoose={choose} onChanged={refresh} />}
    </>
  )
}

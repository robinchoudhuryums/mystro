import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, message } from '../api/client'
import type { ProgressPage, TrackPoint, TrendView } from '../api/types'
import notes from '../analyze/MixNotes.module.css'
import { AskClaude } from '../ui/AskClaude'
import ui from '../ui/Fields.module.css'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'
import { Segments } from '../ui/Segments'
import layout from './Compare.module.css'
import styles from './Progress.module.css'

const WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight']
const TONES = [styles.hook, styles.intro, styles.verse]

interface Measure {
  key: string
  label: string
  unit: string
  of: (track: TrackPoint) => number | null | undefined
  /** How far from zero is fine; null when the value has no "fine" band. */
  fine: number | null
  explain: string
}

const MEASURES: Measure[] = [
  { key: 'sub', label: 'Sub', unit: 'dB', of: (t) => t.band_deltas.sub, fine: 1.5, explain: 'Sub (20 to 60 Hz) against the yardstick each track was measured by.' },
  { key: 'bass', label: 'Bass', unit: 'dB', of: (t) => t.band_deltas.bass, fine: 1.5, explain: 'Bass (60 to 250 Hz) against the yardstick.' },
  { key: 'low_mids', label: 'Low-mids', unit: 'dB', of: (t) => t.band_deltas.low_mids, fine: 1.5, explain: 'Low-mids (250 to 500 Hz) against the yardstick.' },
  { key: 'upper_mids', label: 'Upper-mids', unit: 'dB', of: (t) => t.band_deltas.upper_mids, fine: 1.5, explain: 'Upper-mids (2 to 6 kHz) against the yardstick.' },
  { key: 'air', label: 'Air', unit: 'dB', of: (t) => t.band_deltas.air, fine: 1.5, explain: 'Air (10 to 20 kHz) against the yardstick.' },
  { key: 'hook', label: 'Hook lift', unit: 'LU', of: (t) => t.hook_contrast_lu, fine: null, explain: 'How much louder the hook is than the verse.' },
  { key: 'vocal', label: 'Vocal pitch', unit: 'cents', of: (t) => t.vocal_mean_cents, fine: 10, explain: 'How sharp or flat the vocal sits on average, for tracks with a pitch report.' },
]

function Chart({ tracks }: { tracks: TrackPoint[] }) {
  const [key, setKey] = useState('sub')
  const measure = MEASURES.find((option) => option.key === key) ?? MEASURES[0]
  const points = tracks.map((track) => ({ track, value: measure.of(track) ?? null }))
  const values = points.map((point) => point.value).filter((value): value is number => value !== null)
  const reach = Math.max(1, ...values.map(Math.abs))
  const text = values.length
    ? `${measure.label} for ${values.length} tracks, oldest first: ${values.map((value) => value.toFixed(1)).join(', ')} ${measure.unit}`
    : `No track has a figure for ${measure.label.toLowerCase()} yet`
  return (
    <Panel title="Track by track" status={measure.unit}>
      <div role="group" aria-label="Measure" className={styles.measures}>
        {MEASURES.map((option) => (
          <button key={option.key} type="button" aria-pressed={option.key === measure.key} onClick={() => setKey(option.key)}>
            {option.label}
          </button>
        ))}
      </div>
      <div role="img" aria-label={text} className={styles.chart}>
        {points.map(({ track, value }) => {
          const share = value === null ? 0 : (Math.abs(value) / reach) * 50
          const fine = value !== null && measure.fine !== null && Math.abs(value) <= measure.fine
          return (
            <div key={track.run_id} className={styles.column} title={track.title}>
              <div className={styles.plot}>
                {value !== null && (
                  <span className={fine || measure.fine === null ? styles.barFine : styles.bar} style={value >= 0 ? { bottom: '50%', height: `${share}%` } : { top: '50%', height: `${share}%` }} />
                )}
              </div>
              <div className="mono small">{value === null ? 'n/a' : value.toFixed(1)}</div>
              <div className={styles.title}>{track.title}</div>
            </div>
          )
        })}
      </div>
      <p className="small muted">
        {measure.explain} Oldest on the left; bars above the middle line are over, below it under.
        {measure.fine !== null && ` Within ${measure.fine} ${measure.unit} is fine.`}
      </p>
    </Panel>
  )
}

function Trend({ trend }: { trend: TrendView }) {
  return (
    <div className={notes.written}>
      <p className={notes.summary}>{trend.body.summary}</p>
      <ol className={notes.issues}>
        {trend.body.habits.map((habit) => (
          <li key={habit.title}>
            <h3>{habit.title}</h3>
            <dl>
              <dt>Evidence</dt>
              <dd>{habit.evidence}</dd>
              <dt>Why it matters</dt>
              <dd>{habit.why_it_matters}</dd>
              <dt>Exercise</dt>
              <dd>{habit.exercise}</dd>
              <dt>It worked when</dt>
              <dd>{habit.how_to_tell_it_worked}</dd>
            </dl>
          </li>
        ))}
      </ol>
      {trend.body.caveats.length > 0 && (
        <ul>
          {trend.body.caveats.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
      <p className="small muted">
        {trend.served_by}, {trend.cached ? 'a stored answer at no charge' : `$${trend.cost_usd.toFixed(3)}`}. Written
        from measurements only.
      </p>
    </div>
  )
}

export function Progress() {
  const [page, setPage] = useState<ProgressPage | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [model, setModel] = useState<string | null>(null)

  useEffect(() => {
    api.get<ProgressPage>('/api/progress').then(setPage, (reason: unknown) => setError(message(reason)))
  }, [])

  if (error) return <ScreenHeader meta={['Not available']} title="What keeps happening." lede={error} />
  if (!page) return <ScreenHeader meta={['Loading']} title="What keeps happening." lede="Reading your tracks." />

  const chosen = model ?? page.notes_setup.default_model
  const tests = [...page.blind_tests].reverse()
  const isMaster = (label: string) => label.startsWith('Master')
  const withMaster = tests.filter((test) => test.ranking.some(isMaster))
  const masterWins = withMaster.filter((test) => isMaster(test.winner)).length
  const withVocal = page.tracks.filter((track) => track.vocal_in_tune_share !== null).length
  const lede = page.habits.length
    ? `${WORDS[page.habits.length] ?? page.habits.length} habit${page.habits.length === 1 ? '' : 's'} across your last ${page.considered} tracks. Fixing one of these in the mix does more than any mastering setting.`
    : page.tracks.length < 3
      ? 'A habit needs at least three tracks showing the same thing. Analyze a few more bounces and they will appear here.'
      : `Nothing repeats across your last ${page.considered} tracks.`

  return (
    <>
      <ScreenHeader meta={[`${page.tracks.length} tracks`, `${page.habits.length} habits`, `${page.blind_tests.length} blind tests`]} title="What keeps happening." lede={lede} />
      <div className={layout.columns}>
        <div className={layout.main}>
          <Panel hero title="Habits" status="Confidence grows as more tracks agree">
            {page.habits.length === 0 && <p className="muted">No habits yet.</p>}
            {page.habits.map((habit, index) => (
              <div key={habit.code} className={`${styles.habit} ${TONES[index % TONES.length]}`}>
                <div className={styles.habitRow}>
                  <span className={styles.statement}>{habit.statement}</span>
                  <span className="mono">{Math.round(habit.confidence * 100)}%</span>
                </div>
                <Segments count={40} lit={Math.round(habit.confidence * 40)} tall />
                <div className="small">
                  On {habit.tracks} of {habit.considered} tracks{habit.examples.length ? `. Most recently ${habit.examples.join(', ')}.` : '.'}
                </div>
              </div>
            ))}
          </Panel>
          {page.tracks.length > 0 && <Chart tracks={page.tracks} />}
        </div>
        <div className={layout.side}>
          <Panel title="Turn these into practice" tone="accent" status={page.trend ? 'Written' : 'Optional'}>
            <p className="small">
              Claude reads the numbers behind these habits and gives one exercise for each, with a way to tell whether
              it worked. Only measurements are sent, never audio.
            </p>
            <label className={ui.field}>
              <span className="label">Model</span>
              <select value={chosen} onChange={(event) => setModel(event.target.value)}>
                {page.notes_setup.models.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <AskClaude<TrendView> previewUrl="/api/progress/trends/preview" sendUrl="/api/progress/trends" request={{ model: chosen }} stale={chosen} stored={page.trend}>
              {(trend) => <Trend trend={trend} />}
            </AskClaude>
          </Panel>
          <Panel title="Blind tests">
            {tests.length === 0 ? (
              <p className="muted">
                None yet. Run one from the player in <Link to="/compare" style={{ textDecoration: 'underline' }}>Compare</Link>.
              </p>
            ) : (
              <>
                <div className={styles.big}>
                  {masterWins} of {withMaster.length}
                </div>
                <div className="muted">
                  times you preferred a master without knowing which was which.
                  {tests.length > withMaster.length && ` ${tests.length - withMaster.length} more had no master in them.`}
                </div>
                <div className={styles.blocks} role="img" aria-label={`Winners, oldest first: ${tests.map((test) => test.winner).join(', ')}`}>
                  {tests.map((test) => (
                    <span key={test.created_at} className={isMaster(test.winner) ? styles.won : undefined} title={`${test.title}: ${test.ranking.join(' over ')}`} />
                  ))}
                </div>
                <ul className={ui.rows}>
                  {page.blind_tests.slice(0, 5).map((test) => (
                    <li key={test.created_at}>
                      <span>{test.title}</span>
                      <span className="mono small">{test.ranking.join(' > ')}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Panel>
          <Panel title="What this is built from">
            <dl className={ui.rows}>
              <div>
                <dt>Tracks analyzed</dt>
                <dd>{page.tracks.length}</dd>
              </div>
              <div>
                <dt>With a vocal pitch report</dt>
                <dd>{withVocal}</dd>
              </div>
              <div>
                <dt>Most common flag</dt>
                <dd>{page.flags[0] ? `${page.flags[0].code.replace(/_/g, ' ')}, ${page.flags[0].tracks} tracks` : 'none'}</dd>
              </div>
            </dl>
          </Panel>
        </div>
      </div>
    </>
  )
}

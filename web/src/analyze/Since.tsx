import { useEffect, useState } from 'react'
import { api, message } from '../api/client'
import type { BandMove, Bounce, ChangeState, ChangesView, FindingChange } from '../api/types'
import { when } from '../master/words'
import type { Player } from '../player/engine'
import { clock } from '../player/levels'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import styles from './Since.module.css'

/** The groups that are listed, worst news first. What stayed as it was is folded away. */
const GROUPS: { state: ChangeState; title: string }[] = [
  { state: 'new', title: 'New' },
  { state: 'worse', title: 'Still there, worse' },
  { state: 'better', title: 'Still there, better' },
  { state: 'cleared', title: 'Cleared' },
]

const WORDS: Record<ChangeState, string> = { new: 'new', worse: 'worse', same: 'as before', better: 'better', cleared: 'cleared' }

const LOUDNESS: { key: keyof ChangesView['loudness']; name: string; unit: string }[] = [
  { key: 'lufs_i', name: 'Loudness', unit: 'LU' },
  { key: 'true_peak_db', name: 'true peak', unit: 'dB' },
  { key: 'lra', name: 'loudness range', unit: 'LU' },
  { key: 'crest_db', name: 'crest', unit: 'dB' },
]

function signed(value: number): string {
  return `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(1)}`
}

function named(bounce: Bounce): string {
  return `${bounce.file}, ${bounce.kind === 'master' ? 'mastered' : 'analyzed'} ${when(bounce.created_at)}`
}

function tally(view: ChangesView): string {
  const parts = (Object.keys(WORDS) as ChangeState[]).filter((state) => view.counts[state] > 0)
  return parts.length ? parts.map((state) => `${view.counts[state]} ${WORDS[state]}`).join(', ') : 'No findings'
}

function Rows({ rows, player }: { rows: FindingChange[]; player?: Player }) {
  return (
    <ul className={styles.rows}>
      {rows.map((row) => (
        <li key={`${row.code}-${row.at_s}-${row.message}`} className={styles.row}>
          <span aria-hidden="true" className={`${styles.dot} ${styles[row.severity]}`} />
          <span className={styles.message}>
            {row.message}
            {row.before && <span className={`small muted ${styles.before}`}>Before: {row.before}</span>}
          </span>
          {row.at_s !== null && (row.state === 'cleared' || !player) && <span className="mono small muted">{clock(row.at_s)}</span>}
          {row.at_s !== null && row.state !== 'cleared' && player && (
            <Button mono aria-label={`Jump to ${clock(row.at_s)}`} onClick={() => player.seek(row.at_s ?? 0)}>
              {clock(row.at_s)}
            </Button>
          )}
        </li>
      ))}
    </ul>
  )
}

function Balance({ bands, against }: { bands: BandMove[]; against: string }) {
  const moved = bands.filter((band) => band.moved !== 'same')
  if (moved.length === 0) return null
  return (
    <div className={styles.group}>
      <h3 className="label">Balance against {against}</h3>
      <ul className={styles.rows}>
        {moved.map((band) => (
          <li key={band.band} className={styles.row}>
            <span className={styles.message}>
              {band.label} moved {band.moved === 'toward' ? 'closer to it' : 'further from it'}
            </span>
            <span className="mono small muted">
              {signed(band.before_db)} then, {signed(band.after_db)} dB now
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

interface Props {
  runId: string
  /** With a player, a finding that is still in the bounce gets a button that jumps to it. */
  player?: Player
}

/**
 * What this bounce did to the findings of the one before it. A track's first bounce shows
 * nothing; a run with nothing to be compared with says why, and offers the track's other runs.
 */
export function Since({ runId, player }: Props) {
  const [picked, setPicked] = useState('')
  const [loaded, setLoaded] = useState<{ url: string; view: ChangesView | null; error: string | null } | null>(null)
  const url = `/api/runs/${runId}/changes${picked ? `?against=${encodeURIComponent(picked)}` : ''}`

  useEffect(() => {
    let current = true
    api.get<ChangesView>(url).then(
      (view) => current && setLoaded({ url, view, error: null }),
      (reason: unknown) => current && setLoaded({ url, view: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
  }, [url])

  if (!loaded) return null
  const title = picked ? 'Since an earlier run' : 'Since the last bounce'
  if (loaded.error !== null || !loaded.view) {
    return (
      <Panel title={title}>
        <p role="alert">This bounce could not be compared: {loaded.error}</p>
      </Panel>
    )
  }
  const view = loaded.view
  if (!view.against && view.others.length === 0) return null

  const waiting = loaded.url !== url
  const others = view.others
  const group = (state: ChangeState) => view.findings.filter((finding) => finding.state === state)
  const same = group('same')
  const loudness = LOUDNESS.filter(({ key }) => view.loudness[key] !== undefined)
  return (
    <Panel title={title} status={view.against ? tally(view) : undefined}>
      <div className={styles.since} aria-busy={waiting}>
        {view.against ? (
          <p className="small muted">Compared with {named(view.against)}.</p>
        ) : (
          <p className="muted">{view.reason}</p>
        )}
        {view.warnings.map((warning) => (
          <p key={warning} className={styles.note}>
            {warning}
          </p>
        ))}
        {view.against && view.findings.length === 0 && <p>Nothing was flagged then, and nothing is now.</p>}
        {GROUPS.map(({ state, title: heading }) => {
          const rows = group(state)
          if (rows.length === 0) return null
          return (
            <div key={state} className={styles.group}>
              <h3 className="label">
                {heading} <span className="mono">{rows.length}</span>
              </h3>
              <Rows rows={rows} player={player} />
            </div>
          )
        })}
        {same.length > 0 && (
          <details className={styles.same}>
            <summary>{same.length} as before</summary>
            <Rows rows={same} player={player} />
          </details>
        )}
        {view.bands_against && <Balance bands={view.bands} against={view.bands_against} />}
        {loudness.length > 0 && (
          <p className="mono small muted">
            {loudness.map(({ key, name, unit }) => `${name} ${signed(view.loudness[key] ?? 0)} ${unit}`).join(', ')}
          </p>
        )}
        {(others.length > 1 || (!view.against && others.length > 0) || picked) && (
          <label className={styles.picker}>
            <span className="label">Compare with</span>
            <select value={picked} onChange={(event) => setPicked(event.target.value)}>
              <option value="">The last bounce</option>
              {others.map((other) => (
                <option key={other.run_id} value={other.run_id}>
                  {named(other)}
                  {other.same_file ? ' (this same file)' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
    </Panel>
  )
}

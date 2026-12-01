import { useState } from 'react'
import { api, message } from '../api/client'
import type { BlindSaved, SectionView } from '../api/types'
import { Button } from '../ui/Button'
import type { Failed, Player, PlayerState } from './engine'
import { LETTERS, clock } from './levels'
import type { BlindResult } from './levels'
import styles from './PlayerPanel.module.css'
import { usePosition } from './usePlayer'
import { Waveform } from './Waveform'

interface Props {
  player: Player
  state: PlayerState
  /** The track's slug: where a blind test is filed. */
  track: string
  sections: SectionView[]
  /** `list` stacks the versions with what each is played at; for more than a few. */
  layout?: 'row' | 'list'
  /** Offer loop points at the playhead, as well as looping a section. */
  freeLoop?: boolean
  /** Versions the server could not offer at all, shown with the ones that failed to load. */
  unavailable?: Failed[]
}

const TONE: Record<string, string> = { hook: styles.hook, verse: styles.verse }
const DIGIT_TONE = [styles.digitInfo, '', styles.digitRef]

function played(gain: number): string {
  const db = 20 * Math.log10(gain)
  return Math.abs(db) < 0.05 ? 'as it is' : `played ${db > 0 ? '+' : ''}${db.toFixed(1)} dB`
}

function Versions({ player, state, layout }: { player: Player; state: PlayerState; layout: 'row' | 'list' }) {
  const { sources, active, blind } = state
  const list = layout === 'list'
  return (
    <div role="group" aria-label="Version" className={list ? styles.versionList : styles.versions}>
      {player.order().map((index, slot) => {
        const source = sources[index]
        const hidden = blind !== null && !blind.revealed
        const name = blind ? LETTERS[slot] + (hidden ? '' : ` = ${source.label}`) : source.label
        return (
          <button
            key={source.id}
            type="button"
            aria-pressed={index === active}
            className={list ? styles.versionRow : styles.version}
            onClick={() => player.select(index)}
          >
            <span className={blind ? undefined : DIGIT_TONE[slot]}>{slot + 1}</span>
            <span className={styles.versionName}>{name}</span>
            {!blind && (
              <span>
                {source.lufs.toFixed(1)}
                {list && ` LUFS, ${played(player.gain(index))}`}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

function BlindTest({ player, state, track }: { player: Player; state: PlayerState; track: string }) {
  const [saved, setSaved] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  // The result is kept once revealed: a reveal cannot be undone, so a save that fails has
  // to be able to go again.
  const [result, setResult] = useState<BlindResult | null>(null)
  const blind = state.blind
  if (blind === null) return null
  const ready = blind.ranking.length === state.sources.length

  const save = (found: BlindResult) => {
    const winner = state.sources.find((source) => source.id === found.revealed[found.ranking[0]])
    setError(null)
    api
      .post<BlindSaved>('/api/blind-tests', found)
      .then(() => setSaved(`Saved. You preferred ${winner?.label ?? 'that one'}.`))
      .catch((reason: unknown) => setError(`Not saved: ${message(reason)}`))
  }
  const reveal = () => {
    const found = player.reveal(track)
    if (found === null) return
    setResult(found)
    save(found)
  }

  return (
    <div className={styles.blind}>
      <div className="label">
        {blind.revealed ? 'Revealed' : 'Blind test: levels are matched. Rank them best to worst, then reveal.'}
      </div>
      <div className={styles.ranks}>
        {blind.order.map((index, slot) => {
          const place = blind.ranking.indexOf(index)
          return (
            <Button key={index} mono disabled={blind.revealed} onClick={() => player.rank(index)}>
              {place >= 0 ? `${LETTERS[slot]} is #${place + 1}` : `Rank ${LETTERS[slot]}`}
            </Button>
          )
        })}
        {!blind.revealed && (
          <Button variant="primary" disabled={!ready} onClick={reveal}>
            Reveal and save
          </Button>
        )}
      </div>
      {saved && <p role="status">{saved}</p>}
      {error && <p role="alert">{error}</p>}
      {error && result && !saved && (
        <Button mono onClick={() => save(result)}>
          Try saving again
        </Button>
      )}
    </div>
  )
}

export function PlayerPanel({ player, state, track, sections, layout = 'row', freeLoop = false, unavailable = [] }: Props) {
  const position = usePosition(player, state)
  const { duration, loop, blind, status } = state
  const ready = status === 'ready'
  // One section is no map of the song: the strip and the loop button need at least two.
  const parts = sections.length > 1 && duration > 0 ? sections : []
  const current = parts.find((part) => position >= part.start_s && position < part.end_s)
  const looped = loop && parts.find((part) => part.start_s === loop[0] && part.end_s === loop[1])

  return (
    <div className={styles.player}>
      <div className={styles.top}>
        <Versions player={player} state={state} layout={layout} />
        <div className={styles.toggles}>
          <Button
            mono
            aria-pressed={state.matched || blind !== null}
            disabled={blind !== null || !ready}
            onClick={() => player.setMatched(!state.matched)}
          >
            <span aria-hidden="true" className={state.matched || blind ? styles.ledOn : styles.led} />
            Match loudness
          </Button>
          <Button
            mono
            aria-pressed={blind !== null}
            disabled={!ready || state.sources.length < 2 || state.sources.length > LETTERS.length}
            onClick={() => (blind ? player.endBlind() : player.startBlind())}
          >
            {blind ? 'Leave blind test' : 'Blind test'}
          </Button>
        </div>
      </div>

      <BlindTest key={blind ? blind.order.join() : 'none'} player={player} state={state} track={track} />

      {status === 'loading' && <p className="label">Loading audio</p>}
      {status === 'error' && <p role="alert">{state.error}</p>}
      {[...unavailable, ...(ready ? state.failed : [])].map((miss) => (
        <p key={miss.label} role="alert" className="small">
          {miss.label} is not in the player: {miss.reason}.
        </p>
      ))}

      <Waveform player={player} state={state} position={position} />

      {parts.length > 0 && (
        <div role="group" aria-label="Sections" className={styles.sections}>
          {parts.map((part) => (
            <button
              key={part.start_s}
              type="button"
              aria-pressed={part === current}
              title={`${part.label}, ${clock(part.start_s)} to ${clock(part.end_s)}, ${part.lufs.toFixed(1)} LUFS`}
              className={`${styles.section} ${TONE[part.kind] ?? styles.other}`}
              style={{ flexGrow: Math.max(1, part.end_s - part.start_s) }}
              onClick={() => player.seek(part.start_s)}
            >
              {part.label}
            </button>
          ))}
        </div>
      )}

      <div className={styles.transport}>
        <button
          type="button"
          aria-label={state.playing ? 'Pause' : 'Play'}
          disabled={!ready}
          className={styles.play}
          onClick={() => player.toggle()}
        >
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18">
            {state.playing ? (
              <>
                <rect x="3" y="2" width="4" height="14" fill="currentColor" />
                <rect x="11" y="2" width="4" height="14" fill="currentColor" />
              </>
            ) : (
              <path d="M5 2.5v13l10-6.5z" fill="currentColor" />
            )}
          </svg>
        </button>
        <div className={styles.time}>
          {clock(position, true)}
          <span> / {clock(duration, true)}</span>
        </div>
        {current && (
          <Button
            mono
            aria-pressed={Boolean(looped)}
            onClick={() => (looped ? player.setLoop(null, null) : player.setLoop(current.start_s, current.end_s))}
          >
            {looped ? `Looping ${looped.label}` : `Loop ${current.label}`}
          </Button>
        )}
        {freeLoop && ready && (
          <div role="group" aria-label="Loop" className={styles.loop}>
            <Button mono onClick={() => player.setLoop(position, loop ? loop[1] : null)}>
              Loop from here
            </Button>
            <Button mono onClick={() => player.setLoop(loop ? loop[0] : 0, position)}>
              Loop to here
            </Button>
            {loop && (
              <Button mono onClick={() => player.setLoop(null, null)}>
                Clear loop
              </Button>
            )}
          </div>
        )}
        {loop && !looped && (
          <div className="label">
            Looping {clock(loop[0])} to {clock(loop[1])}
          </div>
        )}
        {ready && (
          <div className={`label ${styles.hint}`}>
            Keys 1 to {Math.min(9, state.sources.length)} switch version / Space plays
          </div>
        )}
      </div>
    </div>
  )
}

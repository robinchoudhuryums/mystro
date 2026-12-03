import { useMemo, useRef } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { Player, PlayerState } from './engine'
import { clock } from './levels'
import styles from './Waveform.module.css'

const BARS = 140
const RULER_MARKS = 6
const STEP_S = 5

interface Props {
  player: Player
  state: PlayerState
  position: number
}

/**
 * The selected version's waveform. Click or drag to move the playhead; arrows step 5 s.
 * A drag is silent, and playback picks up where the pointer lets go.
 */
export function Waveform({ player, state, position }: Props) {
  const track = useRef<HTMLDivElement>(null)
  const { duration, active, blind, loop, status } = state
  // During a blind test the picture must not give the version away.
  const shown = blind ? 0 : active

  const bars = useMemo(() => {
    if (status !== 'ready') return []
    const all = state.sources.map((_, index) => player.peaks(index, BARS))
    const scale = Math.max(1e-6, ...(blind ? all[0] : all.flat()))
    return all[shown].map((peak) => Math.max(0.04, peak / scale))
  }, [player, state.sources, status, shown, blind])

  const share = duration > 0 ? Math.min(1, position / duration) : 0
  const played = Math.floor(share * BARS)

  const dragTo = (event: PointerEvent<HTMLDivElement>) => {
    const box = track.current?.getBoundingClientRect()
    if (!box || duration === 0) return
    player.scrub(((event.clientX - box.left) / box.width) * duration)
  }

  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const moves: Record<string, number> = {
      ArrowLeft: position - STEP_S,
      ArrowRight: position + STEP_S,
      Home: 0,
      End: duration,
    }
    if (event.key in moves) {
      event.preventDefault()
      player.seek(moves[event.key])
    }
  }

  return (
    <div className={styles.wave}>
      <div
        ref={track}
        role="slider"
        tabIndex={0}
        aria-label="Position"
        aria-valuemin={0}
        aria-valuemax={Math.round(duration)}
        aria-valuenow={Math.round(position)}
        aria-valuetext={`${clock(position)} of ${clock(duration)}`}
        className={styles.track}
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId)
          dragTo(event)
        }}
        onPointerMove={(event) => event.buttons === 1 && dragTo(event)}
        onPointerUp={() => player.release()}
        onPointerCancel={() => player.release()}
        onLostPointerCapture={() => player.release()}
        onKeyDown={onKey}
      >
        <span aria-hidden="true" className={styles.midline} />
        {loop && duration > 0 && (
          <span
            aria-hidden="true"
            className={styles.loop}
            style={{ left: `${(loop[0] / duration) * 100}%`, width: `${((loop[1] - loop[0]) / duration) * 100}%` }}
          />
        )}
        <span aria-hidden="true" className={styles.bars}>
          {bars.map((height, index) => (
            <span
              key={index}
              className={index < played ? styles.played : styles.bar}
              style={{ height: `${Math.round(height * 92)}%` }}
            />
          ))}
        </span>
        {status === 'ready' && (
          <>
            <span aria-hidden="true" className={styles.playhead} style={{ left: `${share * 100}%` }} />
            <span
              aria-hidden="true"
              className={share > 0.9 ? styles.tagLeft : styles.tag}
              style={{ left: `${share * 100}%` }}
            >
              {clock(position, true)}
            </span>
          </>
        )}
      </div>
      <div aria-hidden="true" className={styles.ruler}>
        {Array.from({ length: duration > 0 ? RULER_MARKS + 1 : 0 }, (_, mark) => (
          <span key={mark} style={{ left: `${(mark / RULER_MARKS) * 100}%` }}>
            {clock((mark / RULER_MARKS) * duration)}
          </span>
        ))}
      </div>
    </div>
  )
}

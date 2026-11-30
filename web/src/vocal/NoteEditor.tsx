import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { NoteEdits, NoteView, PitchReportView } from '../api/types'
import styles from './NoteEditor.module.css'
import { describe, moved, noteName, pitchClass, rows, stateOf, targetOf, toggled } from './notes'

const ROW = 22
const LEAP = 1.5

interface Props {
  report: PitchReportView
  edits: NoteEdits
  onChange: (edits: NoteEdits) => void
}

/**
 * Piano roll of the sung notes. The thin line is where a note was sung, the bar where it
 * will go. Click a bar to leave that note alone (or to undo an edit); drag it, or use the
 * up and down arrows, to send it to another pitch.
 */
export function NoteEditor({ report, edits, onChange }: Props) {
  const [drag, setDrag] = useState<{ index: number; startY: number; steps: number } | null>(null)
  const dragged = useRef(false)
  const [high, low] = rows(report.notes, edits)
  const pitches = Array.from({ length: high - low + 1 }, (_, i) => high - i)
  const duration = Math.max(report.duration_s, 0.01)
  const top = (midi: number) => (high - midi) * ROW

  // The sung pitch as separate strokes: broken where nothing was sung, where the tracker
  // left the drawn range, and where it leapt (a leap between frames is a new note or a
  // tracking slip, not a slide, and a line across it would be a spike).
  const segments: string[] = []
  let open: string[] = []
  let last: number | null = null
  report.curve.forEach((midi, i) => {
    const gone = midi === null || midi > high + 0.5 || midi < low - 0.5
    if (gone || (last !== null && Math.abs(midi - last) > LEAP)) {
      if (open.length > 1) segments.push(open.join(' '))
      open = []
    }
    last = gone ? null : midi
    if (!gone) open.push(`${(i * report.curve_step_s).toFixed(3)},${(high - midi + 0.5).toFixed(3)}`)
  })
  if (open.length > 1) segments.push(open.join(' '))

  const down = (event: PointerEvent<HTMLButtonElement>, note: NoteView) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    setDrag({ index: note.index, startY: event.clientY, steps: 0 })
  }
  const move = (event: PointerEvent<HTMLButtonElement>) => {
    if (!drag) return
    const steps = Math.round((drag.startY - event.clientY) / ROW)
    if (steps !== drag.steps) setDrag({ ...drag, steps })
  }
  const up = (note: NoteView) => {
    if (drag && drag.steps !== 0) {
      dragged.current = true
      onChange(moved(note, edits, drag.steps))
    }
    setDrag(null)
  }
  const click = (note: NoteView) => {
    if (dragged.current) dragged.current = false
    else onChange(toggled(note, edits))
  }
  const key = (event: KeyboardEvent<HTMLButtonElement>, note: NoteView) => {
    const step = event.key === 'ArrowUp' ? 1 : event.key === 'ArrowDown' ? -1 : 0
    if (step !== 0) {
      event.preventDefault()
      onChange(moved(note, edits, step))
    }
  }

  return (
    <div className={styles.editor}>
      <div aria-hidden="true" className={styles.labels}>
        {pitches.map((midi) => (
          <span key={midi} className={report.scale_notes.includes(pitchClass(midi)) ? styles.inScale : undefined}>
            {noteName(midi)}
          </span>
        ))}
      </div>
      <div className={styles.roll} style={{ height: pitches.length * ROW }}>
        {pitches.map((midi) => (
          <span
            key={midi}
            aria-hidden="true"
            className={report.scale_notes.includes(pitchClass(midi)) ? styles.rowIn : styles.row}
            style={{ top: top(midi) }}
          />
        ))}
        <svg aria-hidden="true" viewBox={`0 0 ${duration} ${pitches.length}`} preserveAspectRatio="none" className={styles.curve}>
          {segments.map((points) => (
            <polyline key={points.slice(0, 24)} points={points} />
          ))}
        </svg>
        {report.notes.map((note) => {
          const dragging = drag?.index === note.index ? drag.steps : 0
          const target = Math.round(targetOf(note, edits)) + dragging
          const left = `${(note.start_s / duration) * 100}%`
          const width = `${((note.end_s - note.start_s) / duration) * 100}%`
          const state = stateOf(note, edits)
          return (
            <span key={note.index}>
              <button
                type="button"
                aria-label={describe(note, edits)}
                title={describe(note, edits)}
                className={`${styles.note} ${styles[state]}`}
                style={{ left, width, top: top(state === 'alone' ? Math.round(note.center) : target) + 3 }}
                onPointerDown={(event) => down(event, note)}
                onPointerMove={move}
                onPointerUp={() => up(note)}
                onClick={() => click(note)}
                onKeyDown={(event) => key(event, note)}
              >
                {note.index + 1}
              </button>
              <span aria-hidden="true" className={styles.sung} style={{ left, width, top: top(note.center) + ROW / 2 - 1 }} />
            </span>
          )
        })}
      </div>
    </div>
  )
}

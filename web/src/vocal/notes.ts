// What the note editor does to a note, kept apart from the drawing.

import type { NoteEdits, NoteView } from '../api/types'

const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

/** 60 is C4. */
export function noteName(midi: number): string {
  const rounded = Math.round(midi)
  return `${NAMES[((rounded % 12) + 12) % 12]}${Math.floor(rounded / 12) - 1}`
}

export function pitchClass(midi: number): string {
  return NAMES[((Math.round(midi) % 12) + 12) % 12]
}

/** Where a note will be sent: the hand-set pitch if there is one, else the scale's. */
export function targetOf(note: NoteView, edits: NoteEdits): number {
  return edits[note.index]?.target ?? note.target
}

export type NoteState = 'alone' | 'moved' | 'far' | 'off' | 'fine'

/** How a note is drawn: left alone, moved by hand, or how far off it was sung. */
export function stateOf(note: NoteView, edits: NoteEdits): NoteState {
  const edit = edits[note.index]
  if (edit?.bypass) return 'alone'
  if (edit && edit.target !== null) return 'moved'
  const off = Math.abs(note.cents)
  return off >= 50 ? 'far' : off >= 20 ? 'off' : 'fine'
}

/** A click: undo an edit if the note has one, otherwise leave the note alone. */
export function toggled(note: NoteView, edits: NoteEdits): NoteEdits {
  const next = { ...edits }
  if (next[note.index]) delete next[note.index]
  else next[note.index] = { bypass: true, target: null }
  return next
}

/** Send a note up or down by whole semitones from where it is headed now. */
export function moved(note: NoteView, edits: NoteEdits, semitones: number): NoteEdits {
  if (semitones === 0) return edits
  const target = Math.round(targetOf(note, edits)) + semitones
  const next = { ...edits }
  if (target === Math.round(note.target)) delete next[note.index]
  else next[note.index] = { bypass: false, target }
  return next
}

/** The highest and lowest rows to draw, with a semitone of room either side. */
export function rows(notes: NoteView[], edits: NoteEdits): [number, number] {
  if (notes.length === 0) return [72, 60]
  const pitches = notes.flatMap((note) => [note.center, targetOf(note, edits)])
  return [Math.ceil(Math.max(...pitches)) + 1, Math.floor(Math.min(...pitches)) - 1]
}

/** A long vocal opens showing about this many seconds, so its notes are wide enough to grab. */
const OPENING_VIEW_S = 30
/** The closest zoom still shows about this many seconds. */
const CLOSEST_VIEW_S = 2
const RULER_STEPS_S = [1, 2, 5, 10, 15, 30, 60, 120, 300]
const RULER_MARKS = 8

/** The zoom steps for a vocal: 1 shows all of it, and each next step half as much. */
export function zoomSteps(duration: number): number[] {
  const steps = [1]
  while (duration / (steps[steps.length - 1] * 2) >= CLOSEST_VIEW_S) steps.push(steps[steps.length - 1] * 2)
  return steps
}

/** The zoom a vocal opens at: all of a short one, about half a minute of a long one. */
export function openingZoom(duration: number): number {
  const steps = zoomSteps(duration)
  return steps.find((zoom) => duration / zoom <= OPENING_VIEW_S) ?? steps[steps.length - 1]
}

/** Seconds between the ruler's marks, so that about eight are in view at a time. */
export function rulerStep(visible: number): number {
  return (
    RULER_STEPS_S.find((step) => visible / step <= RULER_MARKS) ?? RULER_STEPS_S[RULER_STEPS_S.length - 1]
  )
}

export function describe(note: NoteView, edits: NoteEdits): string {
  const sung = `${note.name}, ${Math.abs(Math.round(note.cents))} cents ${note.cents >= 0 ? 'sharp' : 'flat'}`
  const state = stateOf(note, edits)
  if (state === 'alone') return `Note ${note.index + 1}, sung ${sung}: left alone`
  const where = noteName(targetOf(note, edits))
  return `Note ${note.index + 1}, sung ${sung}: goes to ${where}${state === 'moved' ? ', set by hand' : ''}`
}

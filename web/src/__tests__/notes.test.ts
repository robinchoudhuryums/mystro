import { expect, test } from 'vitest'
import type { NoteView } from '../api/types'
import { describe, moved, noteName, rows, stateOf, targetOf, toggled } from '../vocal/notes'

const note = (changes: Partial<NoteView> = {}): NoteView => ({
  index: 2,
  start_s: 2,
  end_s: 2.8,
  center: 60.3,
  name: 'C4',
  target: 60,
  target_name: 'C4',
  cents: 30,
  in_key: true,
  spread_cents: 4,
  ...changes,
})

test('note names follow the piano, with 60 as C4', () => {
  expect([noteName(60), noteName(59.6), noteName(58), noteName(72.4), noteName(21)]).toEqual(['C4', 'C4', 'A#3', 'C5', 'A0'])
})

test('a click leaves a note alone, and a click on an edited note undoes the edit', () => {
  const alone = toggled(note(), {})
  expect(alone).toEqual({ 2: { bypass: true, target: null } })
  expect(stateOf(note(), alone)).toBe('alone')
  expect(toggled(note(), alone)).toEqual({})
  expect(toggled(note(), { 2: { bypass: false, target: 62 }, 5: { bypass: true, target: null } })).toEqual({
    5: { bypass: true, target: null },
  })
})

test('moving sends a note by whole semitones, and moving it back clears the edit', () => {
  const up = moved(note(), {}, 2)
  expect(up).toEqual({ 2: { bypass: false, target: 62 } })
  expect(targetOf(note(), up)).toBe(62)
  expect(stateOf(note(), up)).toBe('moved')
  expect(moved(note(), up, -2)).toEqual({})
  expect(moved(note(), up, 1)).toEqual({ 2: { bypass: false, target: 63 } })
  expect(moved(note(), {}, 0)).toEqual({})
  expect(moved(note(), { 2: { bypass: true, target: null } }, -1)).toEqual({ 2: { bypass: false, target: 59 } })
})

test('unedited notes are drawn by how far off they were sung', () => {
  expect([10, -25, 60].map((cents) => stateOf(note({ cents }), {}))).toEqual(['fine', 'off', 'far'])
})

test('the roll covers every sung and target pitch with room either side', () => {
  expect(rows([note(), note({ index: 3, center: 55.2, target: 55 })], {})).toEqual([62, 54])
  expect(rows([note()], { 2: { bypass: false, target: 67 } })).toEqual([68, 59])
  expect(rows([], {})).toEqual([72, 60])
})

test('each note says in words what will happen to it', () => {
  expect(describe(note(), {})).toBe('Note 3, sung C4, 30 cents sharp: goes to C4')
  expect(describe(note({ cents: -12 }), { 2: { bypass: true, target: null } })).toBe('Note 3, sung C4, 12 cents flat: left alone')
  expect(describe(note(), { 2: { bypass: false, target: 62 } })).toBe('Note 3, sung C4, 30 cents sharp: goes to D4, set by hand')
})

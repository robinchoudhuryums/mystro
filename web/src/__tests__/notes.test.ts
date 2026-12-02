import { expect, test } from 'vitest'
import type { NoteView } from '../api/types'
import {
  describe,
  moved,
  noteName,
  openingZoom,
  rows,
  rulerStep,
  stateOf,
  targetOf,
  toggled,
  zoomSteps,
} from '../vocal/notes'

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

test('a long vocal opens zoomed in, and a short one shows whole', () => {
  // Three minutes: each step shows half as much, down to a few seconds across.
  expect(zoomSteps(180)).toEqual([1, 2, 4, 8, 16, 32, 64])
  expect(openingZoom(180)).toBe(8)
  expect(180 / openingZoom(180)).toBeLessThanOrEqual(30)
  expect([zoomSteps(25), openingZoom(25)]).toEqual([[1, 2, 4, 8], 1])
  expect([zoomSteps(6), openingZoom(6)]).toEqual([[1, 2], 1])
  expect(zoomSteps(3)).toEqual([1])
  expect(openingZoom(45)).toBe(2)
  // An hour of audio still opens at a step it has.
  expect(zoomSteps(3600)).toContain(openingZoom(3600))
})

test('the ruler keeps about eight marks in view', () => {
  expect([rulerStep(2.8), rulerStep(22.5), rulerStep(45), rulerStep(180), rulerStep(9000)]).toEqual([1, 5, 10, 30, 300])
})

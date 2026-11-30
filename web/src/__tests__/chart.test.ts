import { expect, test } from 'vitest'
import type { BandView } from '../api/types'
import { area, domain, hz, line, offset, outside, xOf, yOf } from '../analyze/chart'

const band = (changes: Partial<BandView> = {}): BandView => ({
  name: 'sub',
  label: 'Sub',
  low_hz: 20,
  high_hz: 60,
  mix: { level_db: -6, against_reference_db: -3.9, against_curve_db: null },
  master: { level_db: -5, against_reference_db: -1.2, against_curve_db: null },
  range: null,
  ...changes,
})

test('frequencies are spread on a log scale from 20 Hz to 20 kHz', () => {
  expect(xOf(20)).toBe(0)
  expect(xOf(20000)).toBe(1)
  expect(xOf(200)).toBeCloseTo(1 / 3)
  expect(xOf(2000)).toBeCloseTo(2 / 3)
  expect([xOf(5), xOf(50000)]).toEqual([0, 1])
  expect([hz(60), hz(2000), hz(20000)]).toEqual(['60', '2k', '20k'])
})

test('the drawn range sits just above the loudest point and spans at most 60 dB', () => {
  expect(domain([[-12, -30], [-48]])).toEqual([-60, 0])
  expect(domain([[-4, -95]])).toEqual([-60, 0])
  expect(domain([[-21, -33]])).toEqual([-40, -10])
  expect(domain([])).toEqual([-60, 0])
  expect([yOf(0, [-60, 0]), yOf(-30, [-60, 0]), yOf(-90, [-60, 0])]).toEqual([0, 0.5, 1])
})

test('curves become paths across the plot', () => {
  expect(line([20, 20000], [0, -60], [-60, 0], 1000, 300)).toBe('M0.0 0.0 L1000.0 300.0')
  expect(area([20, 20000], [0, 0], [-30, -30], [-60, 0], 1000, 300)).toBe(
    'M0.0 0.0 L1000.0 0.0 L1000.0 150.0 L0.0 150.0 Z',
  )
})

test('a band is judged against the curve when there is one, else the reference', () => {
  expect(offset(band())).toBe(-3.9)
  expect(offset(band(), 'master')).toBe(-1.2)
  const curved = band({ mix: { level_db: -6, against_reference_db: -3.9, against_curve_db: 2.6 } })
  expect(offset(curved)).toBe(2.6)
  expect(offset(band({ master: null }), 'master')).toBeNull()
})

test('only bands past the threshold are called out, in words', () => {
  expect(outside(band(), 3)).toBe('Sub, 20 to 60 Hz: 3.9 dB under')
  expect(outside(band(), 4)).toBeNull()
  const over = band({ label: 'Upper-mids', low_hz: 2000, high_hz: 6000, mix: { level_db: 0, against_reference_db: 3.2, against_curve_db: null } })
  expect(outside(over, 3)).toBe('Upper-mids, 2k to 6k Hz: 3.2 dB over')
  expect(outside(band({ mix: { level_db: null, against_reference_db: null, against_curve_db: null } }), 3)).toBeNull()
})

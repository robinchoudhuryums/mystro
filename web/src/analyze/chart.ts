// Geometry and wording for the tonal-balance chart, kept apart from the drawing.

import type { BandView } from '../api/types'

export const F_LOW = 20
export const F_HIGH = 20000
export const GRID_HZ = [50, 100, 200, 500, 1000, 2000, 5000, 10000]
const SPAN_DB = 60
const PAD_DB = 3

/** Where a frequency sits across the chart, 0 to 1, on a log scale. */
export function xOf(hz: number): number {
  const clamped = Math.min(F_HIGH, Math.max(F_LOW, hz))
  return Math.log10(clamped / F_LOW) / Math.log10(F_HIGH / F_LOW)
}

/** The dB range to draw: a little above the loudest point, and at most 60 dB below that. */
export function domain(series: number[][]): [number, number] {
  const values = series.flat().filter(Number.isFinite)
  if (values.length === 0) return [-SPAN_DB, 0]
  // `|| 0` turns a negative zero from the rounding into a plain zero.
  const top = Math.ceil((Math.max(...values) + PAD_DB) / 10) * 10 || 0
  const bottom = Math.max(top - SPAN_DB, Math.floor((Math.min(...values) - PAD_DB) / 10) * 10)
  return [bottom, top]
}

/** Where a level sits down the chart, 0 at the top to 1 at the bottom. */
export function yOf(db: number, [bottom, top]: [number, number]): number {
  return Math.min(1, Math.max(0, (top - db) / (top - bottom)))
}

function point(hz: number, db: number, range: [number, number], width: number, height: number): string {
  return `${(xOf(hz) * width).toFixed(1)} ${(yOf(db, range) * height).toFixed(1)}`
}

/** An SVG path along one curve. */
export function line(freqs: number[], levels: number[], range: [number, number], width: number, height: number): string {
  return freqs.map((hz, i) => `${i === 0 ? 'M' : 'L'}${point(hz, levels[i], range, width, height)}`).join(' ')
}

/** A closed SVG path between an upper and a lower curve. */
export function area(freqs: number[], upper: number[], lower: number[], range: [number, number], width: number, height: number): string {
  const there = freqs.map((hz, i) => `${i === 0 ? 'M' : 'L'}${point(hz, upper[i], range, width, height)}`)
  const back = freqs.map((hz, i) => `L${point(hz, lower[i], range, width, height)}`).reverse()
  return [...there, ...back, 'Z'].join(' ')
}

export function hz(value: number): string {
  return value >= 1000 ? `${value / 1000}k` : `${value}`
}

/** How far a band sits from its yardstick: the genre curve when there is one, else the reference. */
export function offset(band: BandView, role: 'mix' | 'master' = 'mix'): number | null {
  const figures = band[role]
  if (figures === null) return null
  return figures.against_curve_db ?? figures.against_reference_db
}

/** "Sub, 20 to 60 Hz: 3.9 dB under", or null when the band is within the threshold. */
export function outside(band: BandView, threshold: number): string | null {
  const delta = offset(band)
  if (delta === null || Math.abs(delta) < threshold) return null
  return `${band.label}, ${hz(band.low_hz)} to ${hz(band.high_hz)} Hz: ${Math.abs(delta).toFixed(1)} dB ${delta < 0 ? 'under' : 'over'}`
}

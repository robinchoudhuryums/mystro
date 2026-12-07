import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Bounce, ChangesView, FindingChange } from '../api/types'
import { Since } from '../analyze/Since'
import type { Player } from '../player/engine'
import { fakeServer } from './fakeServer'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const bounce = (changes: Partial<Bounce> = {}): Bounce => ({
  run_id: 'r2',
  created_at: '2026-12-07T10:00:00+00:00',
  kind: 'analyze',
  file: 'song v2.wav',
  same_file: false,
  ...changes,
})

const finding = (changes: Partial<FindingChange>): FindingChange => ({
  code: 'mud',
  state: 'same',
  severity: 'warn',
  message: 'Muddy low mids.',
  before: null,
  at_s: null,
  was: null,
  now: null,
  ...changes,
})

const first = bounce({ run_id: 'r1', file: 'song v1.wav' })
const oldest = bounce({ run_id: 'r0', file: 'song demo.wav' })

const view = (changes: Partial<ChangesView> = {}): ChangesView => ({
  run: bounce(),
  against: first,
  reason: null,
  findings: [
    finding({ code: 'harsh_at', state: 'new', message: 'Harsh for a moment.', at_s: 72 }),
    finding({ code: 'wide_stereo', state: 'worse', message: 'Very wide: 0.2.', before: 'Wide: 0.4.' }),
    finding({ code: 'mud', state: 'same' }),
    finding({ code: 'clipping', state: 'cleared', severity: 'problem', message: 'Clipping: 40 samples.', at_s: 12 }),
  ],
  bands: [
    { band: 'low_mids', label: 'Low mids', before_db: 3.2, after_db: 1.1, moved: 'toward' },
    { band: 'air', label: 'Air', before_db: 0.2, after_db: 0.3, moved: 'same' },
  ],
  bands_against: 'your genre curve',
  loudness: { lufs_i: -0.4, true_peak_db: 0.2 },
  band_levels_db: {},
  sections_lu: {},
  warnings: ['This bounce is 4.0 s shorter than the one before.'],
  counts: { cleared: 1, better: 0, worse: 1, same: 1, new: 1 },
  headline: 'Since the last bounce: 1 cleared, 1 worse, 1 new, 1 as before.',
  others: [first, oldest],
  ...changes,
})

test('a second bounce shows what was cleared, what is new and what moved, without a click', async () => {
  const calls = fakeServer(() => view())
  const seek = vi.fn()
  render(<Since runId="r2" player={{ seek } as unknown as Player} />)

  const panel = await screen.findByRole('region', { name: 'Since the last bounce' })
  expect(calls.map((call) => call.url)).toEqual(['/api/runs/r2/changes'])
  expect(within(panel).getByText('1 new, 1 worse, 1 as before, 1 cleared')).toBeTruthy()
  expect(within(panel).getByText(/Compared with song v1\.wav, analyzed/)).toBeTruthy()
  expect(within(panel).getByText('This bounce is 4.0 s shorter than the one before.')).toBeTruthy()

  const group = (name: RegExp) => within(panel).getByRole('heading', { name }).parentElement as HTMLElement
  expect(within(group(/^New/)).getByText('Harsh for a moment.')).toBeTruthy()
  expect(within(group(/worse/)).getByText('Before: Wide: 0.4.')).toBeTruthy()
  expect(within(group(/^Cleared/)).getByText('Clipping: 40 samples.')).toBeTruthy()
  expect(within(panel).getByText('1 as before')).toBeTruthy()
  expect(within(panel).getByText('Low mids moved closer to it')).toBeTruthy()
  expect(within(panel).queryByText(/Air moved/)).toBeNull()
  expect(within(panel).getByText('Loudness −0.4 LU, true peak +0.2 dB')).toBeTruthy()

  // What is still in the bounce can be jumped to; what was cleared is not there to hear.
  fireEvent.click(within(panel).getByRole('button', { name: 'Jump to 1:12' }))
  expect(seek).toHaveBeenCalledWith(72)
  expect(within(panel).queryByRole('button', { name: 'Jump to 0:12' })).toBeNull()
})

test('another run of the track can be picked to compare with', async () => {
  const calls = fakeServer((call) =>
    call.url.includes('against=r0') ? view({ against: oldest, findings: [], counts: { cleared: 0, better: 0, worse: 0, same: 0, new: 0 } }) : view(),
  )
  render(<Since runId="r2" />)

  fireEvent.change(await screen.findByLabelText('Compare with'), { target: { value: 'r0' } })

  const panel = await screen.findByRole('region', { name: 'Since an earlier run' })
  expect(calls.at(-1)?.url).toBe('/api/runs/r2/changes?against=r0')
  expect(within(panel).getByText(/Compared with song demo\.wav/)).toBeTruthy()
  expect(within(panel).getByText('Nothing was flagged then, and nothing is now.')).toBeTruthy()
})

test("a track's first bounce shows nothing, and one with nothing to compare says why", async () => {
  const empty = { against: null, findings: [], bands: [], bands_against: null, loudness: {}, warnings: [], headline: null }
  const calls = fakeServer((call) =>
    call.url.includes('/r1/')
      ? view({ ...empty, reason: 'This is the first bounce of this track.', others: [] })
      : view({ ...empty, reason: 'Every earlier run of this track is of this same file.', others: [bounce({ run_id: 'r1', same_file: true })] }),
  )
  const { container } = render(<Since runId="r1" />)
  await vi.waitFor(() => expect(calls).toHaveLength(1))
  await Promise.resolve()
  expect(container.textContent).toBe('')
  cleanup()

  render(<Since runId="r2" />)
  const panel = await screen.findByRole('region', { name: 'Since the last bounce' })
  expect(within(panel).getByText('Every earlier run of this track is of this same file.')).toBeTruthy()
  expect(within(panel).getByRole('option', { name: /song v2\.wav, analyzed .* \(this same file\)/ })).toBeTruthy()
})

test('a comparison that cannot be read says so and leaves the screen standing', async () => {
  fakeServer(() => {
    throw new Error('Run not found: r9')
  })
  render(<Since runId="r2" />)
  expect((await screen.findByRole('alert')).textContent).toBe('This bounce could not be compared: Run not found: r9')
})

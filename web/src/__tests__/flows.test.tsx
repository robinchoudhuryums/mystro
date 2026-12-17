import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useSyncExternalStore } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { useJob } from '../api/jobs'
import { BounceForm } from '../master/BounceForm'
import { Player } from '../player/engine'
import { PlayerPanel } from '../player/PlayerPanel'
import { Batch } from '../screens/Batch'
import { Library } from '../screens/Library'
import { Progress } from '../screens/Progress'
import { Release } from '../screens/Release'
import { Stems } from '../screens/Stems'
import { Vocal } from '../screens/Vocal'
import { fakeServer, job, wait } from './fakeServer'

beforeEach(() => localStorage.clear())
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const RUNS = [{ id: 'r1', title: 'Night Drive', kind: 'master', created_at: '2026-12-01T00:00:00Z', genre: 'hip-hop' }]
const HEAD = { id: 'r1', track: 'night-drive', title: 'Night Drive', genre: 'hip-hop', kind: 'master', created_at: '2026-12-01T00:00:00Z' }
const CHOICES = { genres: [], default_genre: null, prefer_closest: false, targets: { lufs: -14, true_peak_dbtp: -1 }, chains: [] }

/** Click, then give the job time to finish and the screen time to settle (or to loop). */
async function press(name: string, ms = 300) {
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name }))
    await wait(ms)
  })
}

test('after versions are made, the release page is read once more and not for ever', async () => {
  const versions = { stem_set: 'logic', separated: false, method: 'm', sum_error_db: -40, versions: [], flags: [] }
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/runs') return RUNS
      if (url === '/api/runs/r1/release') return { run: HEAD, checklist: [], files: [], versions: null, sets: [], has_stems: true, has_master: true }
      if (method === 'POST' && url === '/api/runs/r1/versions') return job('j1')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j1: versions },
  )
  render(
    <MemoryRouter initialEntries={['/release?run=r1']}>
      <Release />
    </MemoryRouter>,
  )
  await screen.findByRole('button', { name: 'Make them' })
  const reads = () => calls.filter((call) => call.method === 'GET' && call.url.endsWith('/release')).length
  const before = reads()
  await press('Make them')
  expect(reads() - before).toBe(1)
})

test('versions are made from the stems chosen, the newest unless another is picked', async () => {
  const sets = [
    { name: 'logic-new', separated: false, source: 'logic', created_at: '2026-12-02T10:00:00Z' },
    { name: 'mdx-2-old', separated: true, source: 'mdx-2', created_at: '2026-12-01T10:00:00Z' },
  ]
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/runs') return RUNS
      if (url === '/api/runs/r1/release') return { run: HEAD, checklist: [], files: [], versions: null, sets, has_stems: true, has_master: true }
      if (method === 'POST' && url === '/api/runs/r1/versions') return job('j1')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j1: { stem_set: 'logic-new', separated: false, method: 'm', sum_error_db: -40, versions: [], flags: [] } },
  )
  render(
    <MemoryRouter initialEntries={['/release?run=r1']}>
      <Release />
    </MemoryRouter>,
  )
  const sent = () => calls.filter((call) => call.method === 'POST').map((call) => call.body)
  await screen.findByRole('button', { name: 'Make them' })
  await press('Make them')
  expect(sent()).toEqual([{ set: 'logic-new' }])

  fireEvent.change(screen.getByRole('combobox', { name: 'From which stems' }), { target: { value: 'mdx-2-old' } })
  await press('Make them again')
  expect(sent()[1]).toEqual({ set: 'mdx-2-old' })
})

test('after a separation, the stems page is read once more and not for ever', async () => {
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/runs') return RUNS
      if (url === '/api/master/choices') return CHOICES
      if (method === 'GET' && url.startsWith('/api/runs/r1/stems')) {
        return { run: HEAD, sets: [], selected: null, diagnosis: null, models: [{ key: 'mdx-2', stems: ['vocals'] }], default_model: 'mdx-2', gain_limit_db: 6 }
      }
      if (method === 'POST' && url === '/api/runs/r1/stems/separate') return job('j2')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j2: { set: 'mdx-2-abc' } },
  )
  render(
    <MemoryRouter initialEntries={['/stems?run=r1']}>
      <Stems />
    </MemoryRouter>,
  )
  await screen.findByRole('button', { name: 'Separate this bounce' })
  const reads = () => calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/runs/r1/stems')).length
  const before = reads()
  await press('Separate this bounce')
  expect(reads() - before).toBe(1)
})

const tuning = (engine: string) => ({ key: 'C major', scale: null, custom_notes: [], retune_ms: 40, humanize: 0.5, amount: 1, preserve_formants: true, formant_shift: 0, note_hold: false, engine })
const vocal = (id: string) => ({ id, track: id.split('/')[0], title: id, label: id, kind: 'dry', created_at: '2026-12-01T00:00:00Z' })
const PRESETS = [
  { name: 'natural', description: 'Gentle', settings: tuning('rubberband') },
  { name: 'hard-tune', description: 'Stepped', settings: tuning('world') },
]

function Where() {
  return <output data-testid="where">{useLocation().search}</output>
}

test('after a vocal is brought in, another can still be chosen', async () => {
  fakeServer(
    ({ method, url }) => {
      if (url === '/api/vocal') {
        return { sources: [vocal('trk/a'), vocal('trk/b')], stems: [{ track: 'trk', label: 'vocal stem, from Logic' }], presets: PRESETS, default_preset: 'natural', engines: [], scales: [] }
      }
      if (method === 'GET' && url.startsWith('/api/vocal/sources/')) {
        return { source: vocal(url.slice('/api/vocal/sources/'.length)), report: null, edits: {}, tuned: [], sources: [] }
      }
      if (method === 'POST' && url === '/api/vocal/open') return job('j3')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j3: { source_id: 'trk/a' } },
  )
  render(
    <MemoryRouter initialEntries={['/vocal']}>
      <Routes>
        <Route
          path="/vocal"
          element={
            <>
              <Vocal />
              <Where />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  )
  const picker = await screen.findByLabelText('The vocal')
  await act(async () => {
    fireEvent.change(picker, { target: { value: 'stems:trk' } })
    await wait(200)
  })
  expect(screen.getByTestId('where').textContent).toBe('?vocal=trk%2Fa')

  await act(async () => {
    fireEvent.change(screen.getByRole('combobox', { name: 'The vocal' }), { target: { value: 'trk/b' } })
    await wait(200)
  })
  expect(screen.getByTestId('where').textContent).toBe('?vocal=trk%2Fb')
})

test('the style and scale chosen are still there, and are what Tune sends, after Check pitch', async () => {
  const report = { key: 'F minor', key_source: 'track', key_confidence: 0.8, scale: 'minor pentatonic', scale_notes: ['F'], duration_s: 10, voiced_share: 0.5, notes: [], in_tune_share: 0.5, mean_cents: 0, mean_abs_cents: 10, out_of_key: [], flags: [], curve_step_s: 0.01, curve: [] }
  let checked = false
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/vocal') return { sources: [vocal('trk/a')], stems: [], presets: PRESETS, default_preset: 'natural', engines: ['rubberband', 'world'], scales: ['minor pentatonic'] }
      if (method === 'GET' && url === '/api/vocal/sources/trk/a') return { source: vocal('trk/a'), report: checked ? report : null, edits: {}, tuned: [], sources: [] }
      if (method === 'POST' && url.endsWith('/report')) {
        checked = true
        return job('j4')
      }
      if (method === 'POST' && url.endsWith('/tune')) return job('j5')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j4: report, j5: null },
  )
  render(
    <MemoryRouter initialEntries={['/vocal?vocal=trk/a']}>
      <Vocal />
    </MemoryRouter>,
  )
  fireEvent.click(await screen.findByRole('radio', { name: /hard-tune/ }))
  fireEvent.click(screen.getByText(/^Advanced/))
  fireEvent.change(screen.getByLabelText('Scale'), { target: { value: 'minor pentatonic' } })
  fireEvent.change(screen.getByLabelText(/Retune speed/), { target: { value: '0' } })
  await press('Check pitch')
  await screen.findByText(/Now measured in F minor/)

  expect((screen.getByRole('radio', { name: /hard-tune/ }) as HTMLInputElement).checked).toBe(true)
  expect((screen.getByLabelText('Scale') as HTMLSelectElement).value).toBe('minor pentatonic')
  await press('Tune', 100)
  const sent = calls.find((call) => call.url.endsWith('/tune'))?.body
  expect(sent).toEqual({ preset: 'hard-tune', retune_ms: 0, key: 'F minor', scale: 'minor pentatonic', custom_notes: [] })
})

function Form() {
  const handle = useJob<{ run_id: string }>()
  const ref = (genre: string, name: string) => ({ spec: `${genre}/${name}`, name, is_default: name === 'a', lufs: -9, quality: null })
  const genres = [
    { name: 'hip-hop', references: [ref('hip-hop', 'a'), ref('hip-hop', 'b')], closest: 'hip-hop/auto', has_curve: false },
    { name: 'trap', references: [ref('trap', 'a'), ref('trap', 'c')], closest: 'trap/auto', has_curve: false },
  ]
  return <BounceForm choices={{ ...CHOICES, genres, default_genre: 'hip-hop' }} recent={[]} job={handle} fromRun="r1" genre="hip-hop" />
}

test('reference suggestions are only offered for the genre they were asked for', async () => {
  const calls = fakeServer(
    ({ method, url }) => {
      if (method === 'POST' && (url === '/api/master/suggest' || url === '/api/master')) return job(url.endsWith('suggest') ? 'j6' : 'j7')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j6: { suggestions: [{ spec: 'hip-hop/b', name: 'b', why: 'nearest in tone', similarity: 0.9 }] }, j7: { run_id: 'r2' } },
  )
  render(<Form />)
  await press('Suggest references for this bounce', 100)
  expect(screen.getByRole('button', { name: /similarity 0.90/ })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'trap' }))
  expect(screen.queryByRole('button', { name: /similarity/ })).toBeNull()
  await press('Master', 50)
  const sent = calls.find((call) => call.url === '/api/master')?.body as FormData
  expect([sent.get('genre'), sent.get('reference')]).toEqual(['trap', 'trap/a'])

  fireEvent.click(screen.getByRole('button', { name: 'hip-hop' }))
  expect(screen.getByRole('button', { name: /similarity 0.90/ })).toBeTruthy()
})

function Runner() {
  const handle = useJob<{ n: number }>()
  return (
    <>
      <button onClick={() => handle.start(async () => job('j8') as never)}>Go</button>
      <output data-testid="job">{handle.error ?? (handle.job?.result ? `done ${handle.job.result.n}` : handle.busy ? 'busy' : 'idle')}</output>
    </>
  )
}

test('a job whose stream drops is asked after once before it is called lost', async () => {
  const finished = fakeServer(() => job('j8', 'done', { n: 7 }), {}, ['j8'])
  render(<Runner />)
  await press('Go', 100)
  expect(screen.getByTestId('job').textContent).toBe('done 7')
  expect(finished.map((call) => call.url)).toEqual(['/api/jobs/j8'])

  cleanup()
  vi.unstubAllGlobals()
  // Still running when asked: it is followed again, and a second drop is final.
  fakeServer(() => job('j8', 'running'), {}, ['j8'])
  render(<Runner />)
  await press('Go', 100)
  expect(screen.getByTestId('job').textContent).toBe('Lost contact with MasterBench before this finished.')
})

test('only a blind test with a master in it counts for or against the masters', async () => {
  const test_ = (winner: string, ranking: string[]) => ({ created_at: `2026-12-0${ranking.length}T00:00:0${winner.length % 10}Z`, title: 'Song', winner, ranking })
  fakeServer(({ url }) => {
    if (url !== '/api/progress') throw new Error(`unexpected ${url}`)
    return {
      tracks: [],
      considered: 0,
      habits: [],
      flags: [],
      blind_tests: [test_('Master', ['Master', 'Mix']), test_('Mix', ['Mix', 'Master at -10 LUFS, Nov 30, 16:53', 'Reference']), test_('Natural', ['Natural', 'Original'])],
      blind_wins: { Master: 1, Mix: 1, Natural: 1 },
      trend: null,
      notes_setup: { models: ['claude-haiku-5-5'], default_model: 'claude-haiku-5-5', key_status: 'none' },
    }
  })
  render(
    <MemoryRouter>
      <Progress />
    </MemoryRouter>,
  )
  expect(await screen.findByText('1 of 2')).toBeTruthy()
  expect(screen.getByText(/1 more had no master in them/)).toBeTruthy()
})

function fakeAudio() {
  const gain = () => ({
    gain: { value: 1, cancelScheduledValues: () => undefined, setValueAtTime: () => undefined, linearRampToValueAtTime: () => undefined },
    connect: <T,>(next: T) => next,
    disconnect: () => undefined,
  })
  const node = () => ({ buffer: null, loop: false, loopStart: 0, loopEnd: 0, connect: <T,>(next: T) => next, disconnect: () => undefined, start: () => undefined, stop: () => undefined })
  return {
    currentTime: 0,
    destination: {},
    resume: async () => undefined,
    close: async () => undefined,
    createGain: gain,
    createBufferSource: node,
    decodeAudioData: async () => ({ duration: 60, numberOfChannels: 1, getChannelData: () => new Float32Array(4) }),
  } as unknown as AudioContext
}

function Panel({ player }: { player: Player }) {
  const state = useSyncExternalStore(player.subscribe, player.getState)
  return <PlayerPanel player={player} state={state} track="night-drive" sections={[]} />
}

test('a blind test that could not be saved can be saved again', async () => {
  let refuse = true
  const calls = fakeServer(({ url }) => {
    if (url !== '/api/blind-tests') throw new Error(`unexpected ${url}`)
    if (refuse) throw new Error('database is locked')
    return { id: 'b1', winner: 'master' }
  })
  const audio = async () => ({ ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8) }) as Response
  const player = new Player(fakeAudio, audio, () => 0.5)
  await player.load([
    { id: 'mix', label: 'Mix', url: '/mix', lufs: -18 },
    { id: 'master', label: 'Master', url: '/master', lufs: -14 },
  ])
  render(<Panel player={player} />)
  fireEvent.click(screen.getByRole('button', { name: 'Blind test' }))
  fireEvent.click(screen.getByRole('button', { name: 'Rank A' }))
  fireEvent.click(screen.getByRole('button', { name: 'Rank B' }))
  await press('Reveal and save', 50)
  expect(screen.getByRole('alert').textContent).toBe('Not saved: database is locked')

  refuse = false
  await press('Try saving again', 50)
  expect(screen.getByRole('status').textContent).toMatch(/^Saved\. You preferred /)
  expect(screen.queryByRole('button', { name: 'Try saving again' })).toBeNull()
  expect(calls).toHaveLength(2)
  expect(calls[1].body).toEqual(calls[0].body)
})

test('after a curve is built, and built again, the library is read once more each time', async () => {
  const ref = { genre: 'hip-hop', name: 'ref', spec: 'hip-hop/ref', is_default: true, lufs: -9, true_peak_dbtp: -1, tempo_bpm: null, key: null, notes: '', quality: null, issues: [], usable_for_curves: true }
  const page = { genres: [{ name: 'hip-hop', references: [ref], curve: null }], pick_closest: false, chains: [], vocal_chains: [], tuning_styles: [], speakers: [], speaker_notice: '' }
  let started = 0
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/library') return page
      if (method === 'POST' && url === '/api/library/curves/hip-hop') return job(`j${++started}`)
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j1: { references: 1 }, j2: { references: 1 } },
  )
  render(
    <MemoryRouter>
      <Library />
    </MemoryRouter>,
  )
  await screen.findByRole('button', { name: 'Build the curve' })
  const reads = () => calls.filter((call) => call.method === 'GET' && call.url === '/api/library').length
  const before = reads()
  await press('Build the curve')
  expect(reads() - before).toBe(1)
  // The second job gives a result that looks the same; it is another job all the same.
  await press('Build the curve')
  expect(reads() - before).toBe(2)
})

test('a set that was stopped is fetched and says how far it got', async () => {
  const track = (n: number) => ({ title: `Song ${n}`, run_id: `r${n}`, lufs_i: -14, loudness_offset_lu: 0, true_peak_dbtp: -1, lra: 5, loudest_section_lufs: -11, band_offsets_db: {}, reference: 'hip-hop/ref' })
  const report = { tracks: [track(1), track(2)], loudness_spread_lu: 0.1, loudest_section_spread_lu: 0.2, max_true_peak_dbtp: -1, flags: [] }
  const whole = { id: 'b1', name: 'Last week', created_at: '2026-12-01T00:00:00Z', run_ids: ['r1', 'r2'], asked: 2, stopped: false, failures: [], report }
  const stopped = { ...whole, id: 'b2', name: 'Night Drive EP', asked: 4, stopped: true }
  const choices = { ...CHOICES, default_genre: 'hip-hop', genres: [{ name: 'hip-hop', references: [{ spec: 'hip-hop/ref', name: 'ref', is_default: true }], closest: 'hip-hop/auto' }] }
  let sets = [whole]
  const calls = fakeServer(
    ({ method, url }) => {
      if (url === '/api/master/choices') return choices
      if (method === 'GET' && url === '/api/batches') return sets
      if (method === 'POST' && url === '/api/batches') {
        // What the engine does with a set that is stopped after two masters.
        sets = [stopped, whole]
        return job('j1')
      }
      throw new Error(`unexpected ${method} ${url}`)
    },
    {},
    [],
    ['j1'],
  )
  render(
    <MemoryRouter>
      <Batch />
    </MemoryRouter>,
  )
  await screen.findByText('Last week')
  expect(screen.queryByText(/This set was stopped/)).toBeNull()

  const files = [1, 2, 3, 4].map((n) => new File(['x'], `Song ${n}.wav`))
  fireEvent.change(screen.getByLabelText(/The bounces/), { target: { files } })
  const reads = () => calls.filter((call) => call.method === 'GET' && call.url === '/api/batches').length
  const before = reads()
  await press('Master the set')
  expect(reads() - before).toBe(1)
  expect(screen.getByText('Night Drive EP')).toBeTruthy()
  expect(screen.getByText('This set was stopped after 2 of 4 tracks. What was finished is kept.')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
})

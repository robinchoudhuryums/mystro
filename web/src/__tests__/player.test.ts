import { expect, test } from 'vitest'
import { Player } from '../player/engine'
import type { Source } from '../player/engine'
import { blindResult, clock, gainFor, loopFrom, peaks, shuffled, wrap } from '../player/levels'

const db = (gain: number) => 20 * Math.log10(gain)

class FakeGain {
  gain = {
    value: 1,
    cancelScheduledValues: () => undefined,
    setValueAtTime: (value: number) => {
      this.gain.value = value
    },
    linearRampToValueAtTime: (value: number) => {
      this.gain.value = value
    },
  }
  connect = <T>(next: T) => next
  disconnect = () => undefined
}

class FakeNode {
  buffer: { duration: number } | null = null
  loop = false
  loopStart = 0
  loopEnd = 0
  started: [number, number] | null = null
  stopped = false
  connect = <T>(next: T) => next
  disconnect = () => undefined
  start(when: number, offset: number) {
    this.started = [when, offset]
  }
  stop() {
    this.stopped = true
  }
}

class FakeContext {
  currentTime = 0
  destination = {}
  nodes: FakeNode[] = []
  gains: FakeGain[] = []
  resume = async () => undefined
  close = async () => undefined
  createBufferSource() {
    const node = new FakeNode()
    this.nodes.push(node)
    return node
  }
  createGain() {
    const gain = new FakeGain()
    this.gains.push(gain)
    return gain
  }
  // The fake "file" is an ArrayBuffer whose byte length is the duration in seconds.
  decodeAudioData = async (data: ArrayBuffer) => ({
    duration: data.byteLength,
    numberOfChannels: 1,
    getChannelData: () => new Float32Array([0, 0.5, -1, 0.25]),
  })
  live() {
    return this.nodes.filter((node) => !node.stopped)
  }
  audible() {
    return this.gains.slice(-3).map((gain) => gain.gain.value)
  }
}

const SOURCES: Source[] = [
  { id: 'mix', label: 'Mix', url: '/mix', lufs: -18 },
  { id: 'master', label: 'Master', url: '/master', lufs: -14 },
  { id: 'reference', label: 'Reference', url: '/reference', lufs: -10 },
]

async function loaded(random: () => number = () => 0.5) {
  const ctx = new FakeContext()
  const fetcher = async (url: string) =>
    ({ ok: url !== '/missing', status: 404, arrayBuffer: async () => new ArrayBuffer(60) }) as Response
  const player = new Player(() => ctx as unknown as AudioContext, fetcher, random)
  await player.load(SOURCES, 'master')
  return { ctx, player, fetcher }
}

test('matching turns every source down to the quietest and boosts none', () => {
  const gains = SOURCES.map((_, index) => db(gainFor(SOURCES, index, true)))
  expect(gains.map((gain) => Math.round(gain * 100) / 100)).toEqual([0, -4, -8])
  expect(SOURCES.map((source, index) => source.lufs + gains[index])).toEqual([-18, -18, -18])
  expect(SOURCES.map((_, index) => gainFor(SOURCES, index, false))).toEqual([1, 1, 1])
  expect(db(gainFor([{ lufs: -14, gain_db: -3 }, { lufs: -14 }], 0, true))).toBeCloseTo(-3)
})

test('the playhead wraps inside a loop and stops at the end without one', () => {
  expect(wrap(12, null, 60)).toBe(12)
  expect(wrap(75, null, 60)).toBe(60)
  expect(wrap(25, [20, 34], 60)).toBe(25)
  expect(wrap(34, [20, 34], 60)).toBe(20)
  expect(wrap(50, [20, 34], 60)).toBe(22)
  expect(loopFrom(20, 34, 60)).toEqual([20, 34])
  expect(loopFrom(20, null, 60)).toEqual([20, 60])
  expect(loopFrom(20, 20.01, 60)).toBeNull()
  expect(loopFrom(null, 34, 60)).toBeNull()
})

test('a blind result maps letters back to what they hid', () => {
  // Slots A, B, C showed sources 2, 0, 1. The listener ranked source 1 best, then 2, then 0.
  const result = blindResult('night-drive', SOURCES, [2, 0, 1], [1, 2, 0])
  expect(result.ranking).toEqual(['C', 'A', 'B'])
  expect(result.revealed).toEqual({ A: 'reference', B: 'mix', C: 'master' })
  expect(result.candidates.map((candidate) => candidate.id)).toEqual(['mix', 'master', 'reference'])
  expect(result.revealed[result.ranking[0]]).toBe('master')
  expect(shuffled(4, () => 0).sort()).toEqual([0, 1, 2, 3])
})

test('peaks take the loudest sample per slice across channels', () => {
  const left = new Float32Array([0, 0.2, -0.9, 0.1, 0, 0, 0.3, -0.3])
  const right = new Float32Array([0.5, 0, 0, 0, 0, -0.1, 0, 1.4])
  expect(peaks([left, right], 4).map((value) => Math.round(value * 10) / 10)).toEqual([0.5, 0.9, 0.1, 1])
  expect(peaks([], 3)).toEqual([0, 0, 0])
  expect([clock(0), clock(47.26), clock(47.26, true), clock(125)]).toEqual(['0:00', '0:47', '0:47.2', '2:05'])
})

test('sources load together and the asked-for one is selected', async () => {
  const { player } = await loaded()
  const state = player.getState()
  expect([state.status, state.duration, state.active, state.matched]).toEqual(['ready', 60, 1, true])
  expect(player.peaks(0, 2)).toEqual([0.5, 1])

  const failing = new Player(
    () => new FakeContext() as unknown as AudioContext,
    async () => ({ ok: false, status: 404 }) as Response,
  )
  await failing.load(SOURCES)
  expect(failing.getState().status).toBe('error')
  expect(failing.getState().error).toContain('Mix: its file is missing')
})

test('a version that cannot be loaded is left out and named, and the rest still play', async () => {
  const ctx = new FakeContext()
  ctx.decodeAudioData = async (data: ArrayBuffer) => {
    if (data.byteLength === 1) throw new Error('Unable to decode audio data')
    return { duration: data.byteLength, numberOfChannels: 1, getChannelData: () => new Float32Array(4) }
  }
  const fetcher = async (url: string) =>
    ({ ok: url !== '/reference', status: 404, arrayBuffer: async () => new ArrayBuffer(url === '/odd' ? 1 : 60) }) as Response
  const player = new Player(() => ctx as unknown as AudioContext, fetcher)
  await player.load([...SOURCES, { id: 'odd', label: 'Odd file', url: '/odd', lufs: -20 }], 'reference')

  const state = player.getState()
  expect(state.status).toBe('ready')
  expect(state.sources.map((source) => source.id)).toEqual(['mix', 'master'])
  expect(state.failed).toEqual([
    { label: 'Reference', reason: 'its file is missing' },
    { label: 'Odd file', reason: 'Unable to decode audio data' },
  ])
  expect(state.active).toBe(0)
  expect(player.order()).toEqual([0, 1])
  // Matching is worked out over what loaded: the mix is the quietest of the two left.
  expect([player.gain(0), player.gain(1)]).toEqual([1, 10 ** (-4 / 20)])
  await player.play()
  expect(ctx.live()).toHaveLength(2)
})

test('all sources start on one clock and only the selected one is heard', async () => {
  const { ctx, player } = await loaded()
  ctx.currentTime = 5
  await player.play()
  expect(ctx.nodes.map((node) => node.started)).toEqual([[5.02, 0], [5.02, 0], [5.02, 0]])
  expect(ctx.audible().map((gain) => Math.round(db(gain || 1e-9)))).toEqual([-180, -4, -180])

  ctx.currentTime = 15.02
  expect(player.position()).toBeCloseTo(10)
})

test('switching keeps every node running and the playhead where it was', async () => {
  const { ctx, player } = await loaded()
  await player.play()
  ctx.currentTime = 12.02
  const before = player.position()
  let notified = 0
  player.subscribe(() => notified++)

  player.select(0)

  expect(player.position()).toBe(before)
  expect(ctx.nodes).toHaveLength(3)
  expect(ctx.live()).toHaveLength(3)
  expect(ctx.audible()).toEqual([1, 0, 0])
  expect(player.getState().active).toBe(0)
  expect(notified).toBe(1)

  player.setMatched(false)
  player.select(2)
  expect(ctx.audible()).toEqual([0, 0, 1])
  player.select(7)
  expect(player.getState().active).toBe(2)
})

test('seeking restarts every source from the new place', async () => {
  const { ctx, player } = await loaded()
  await player.play()
  ctx.currentTime = 3
  player.seek(40)
  expect(ctx.live().map((node) => node.started)).toEqual([[3.02, 40], [3.02, 40], [3.02, 40]])
  expect(ctx.nodes.slice(0, 3).every((node) => node.stopped)).toBe(true)
  player.pause()
  player.seek(999)
  expect(player.position()).toBe(60)
  expect(ctx.live()).toHaveLength(0)
})

test('pausing holds the position, and the end of the track stops playback', async () => {
  const { ctx, player } = await loaded()
  await player.play()
  ctx.currentTime = 20.02
  player.pause()
  ctx.currentTime = 99
  expect(player.position()).toBeCloseTo(20)
  expect(player.getState().playing).toBe(false)

  await player.play()
  ctx.currentTime = 99 + 0.02 + 45
  player.settle()
  expect(player.getState().playing).toBe(false)
  expect(player.position()).toBe(60)
  await player.play()
  expect(player.position()).toBeCloseTo(0)
})

test('a loop is set on every node and holds the playhead inside it', async () => {
  const { ctx, player } = await loaded()
  await player.play()
  ctx.currentTime = 10.02
  player.setLoop(20, 34)
  const live = ctx.live()
  expect(live.map((node) => [node.loop, node.loopStart, node.loopEnd])).toEqual([[true, 20, 34], [true, 20, 34], [true, 20, 34]])
  expect(live[0].started?.[1]).toBe(20)
  ctx.currentTime += 0.02 + 30
  expect(player.position()).toBeCloseTo(22)
  player.settle()
  expect(player.getState().playing).toBe(true)
  player.setLoop(null, null)
  expect(player.getState().loop).toBeNull()
})

test('a blind test has a letter for every version a comparison can hold', async () => {
  const many = (count: number): Source[] =>
    Array.from({ length: count }, (_, index) => ({ id: `v${index}`, label: `Version ${index}`, url: `/v${index}`, lufs: -14 }))
  const fetcher = async () => ({ ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(60) }) as Response

  // Mix, master and reference, three encodings and six speakers: twelve, on one Compare screen.
  const player = new Player(() => new FakeContext() as unknown as AudioContext, fetcher)
  await player.load(many(12))
  player.startBlind()
  player.order().forEach((index) => player.rank(index))
  const result = player.reveal('night-drive')
  expect(result?.ranking).toHaveLength(12)
  expect(result?.ranking.every((letter) => /^[A-L]$/.test(letter))).toBe(true)
  expect(Object.keys(result?.revealed ?? {}).sort().join('')).toBe('ABCDEFGHIJKL')
  expect(new Set(Object.values(result?.revealed ?? {})).size).toBe(12)

  const tooMany = new Player(() => new FakeContext() as unknown as AudioContext, fetcher)
  await tooMany.load(many(27))
  tooMany.startBlind()
  expect(tooMany.getState().blind).toBeNull()
})

test('a blind test shuffles, matches levels, and reveals only when all are ranked', async () => {
  // random() = 0 turns [0, 1, 2] into [1, 2, 0].
  const { ctx, player } = await loaded(() => 0)
  player.setMatched(false)
  await player.play()
  player.startBlind()
  expect(player.order()).toEqual([1, 2, 0])
  expect(player.getState().active).toBe(1)
  expect(ctx.audible().map((gain) => Math.round(db(gain || 1e-9)))).toEqual([-180, -4, -180])

  player.rank(0)
  player.rank(2)
  player.rank(0)
  expect(player.getState().blind?.ranking).toEqual([2])
  expect(player.reveal('night-drive')).toBeNull()
  player.rank(1)
  player.rank(0)
  const result = player.reveal('night-drive')
  expect(result?.ranking).toEqual(['B', 'A', 'C'])
  expect(result?.revealed).toEqual({ A: 'master', B: 'reference', C: 'mix' })
  expect(player.getState().blind?.revealed).toBe(true)
  player.rank(1)
  expect(player.getState().blind?.ranking).toEqual([2, 1, 0])
  expect(player.reveal('night-drive')).toBeNull()

  player.endBlind()
  expect(player.order()).toEqual([0, 1, 2])
  expect(ctx.audible()).toEqual([0, 1, 0])
})

test('a newer load wins over one still in flight', async () => {
  const ctx = new FakeContext()
  let release: (() => void) | undefined
  const slow = new Promise<void>((resolve) => {
    release = resolve
  })
  const fetcher = async (url: string) => {
    if (url === '/mix') await slow
    return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(url === '/other' ? 30 : 60) } as Response
  }
  const player = new Player(() => ctx as unknown as AudioContext, fetcher)
  const first = player.load(SOURCES)
  await player.load([{ id: 'other', label: 'Other', url: '/other', lufs: -12 }])
  release?.()
  await first
  expect(player.getState().sources.map((source) => source.id)).toEqual(['other'])
  expect(player.getState().duration).toBe(30)
})

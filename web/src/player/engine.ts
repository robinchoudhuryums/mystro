// Synced, gain-matched player. Every source plays at once from one clock, each through its
// own gain node, and only the selected one is audible. Switching is a short gain crossfade,
// so the playhead never moves and, with loudness matching on, neither does the level.
// Whatever starts or stops the voices (play, pause, a seek, a loop) fades over the same few
// milliseconds, so a cut in the middle of a wave is not heard as a click.

import { LETTERS, blindResult, gainFor, loopFrom, peaks, shuffled, wrap } from './levels'
import type { BlindResult } from './levels'

const FADE_S = 0.015
const START_DELAY_S = 0.02

export interface Source {
  id: string
  label: string
  url: string
  lufs: number
  gain_db?: number
}

export interface Blind {
  /** `order[slot]` is the index of the source shown in that slot. */
  order: number[]
  /** Source indexes, best first, as far as the listener has ranked them. */
  ranking: number[]
  revealed: boolean
}

export interface Failed {
  label: string
  reason: string
}

export interface PlayerState {
  status: 'empty' | 'loading' | 'ready' | 'error'
  error: string | null
  /** The versions that loaded. One that did not is in `failed`, and the rest play without it. */
  sources: Source[]
  failed: Failed[]
  active: number
  playing: boolean
  matched: boolean
  loop: [number, number] | null
  blind: Blind | null
  duration: number
}

const EMPTY: PlayerState = {
  status: 'empty',
  error: null,
  sources: [],
  failed: [],
  active: 0,
  playing: false,
  matched: true,
  loop: null,
  blind: null,
  duration: 0,
}

interface Voice {
  node: AudioBufferSourceNode
  gain: GainNode
}

type Fetch = (url: string) => Promise<Response>

function why(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason)
}

export class Player {
  private makeContext: () => AudioContext
  private fetcher: Fetch
  private random: () => number
  private ctx: AudioContext | null = null
  private buffers: AudioBuffer[] = []
  /** A shorter version with silence up to the longest one's end, made when a loop needs it. */
  private padded: (AudioBuffer | undefined)[] = []
  private voices: Voice[] = []
  /** Play was asked for and the audio context has not started yet. */
  private starting = false
  /** The playhead is being dragged: playing, but silent until `release`. */
  private held = false
  private offset = 0
  private startedAt = 0
  private loadId = 0
  private listeners = new Set<() => void>()
  private state: PlayerState = EMPTY

  constructor(
    makeContext: () => AudioContext = () => new AudioContext(),
    fetcher: Fetch = (url) => fetch(url),
    random: () => number = Math.random,
  ) {
    this.makeContext = makeContext
    this.fetcher = fetcher
    this.random = random
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  getState = (): PlayerState => this.state

  private set(changes: Partial<PlayerState>): void {
    this.state = { ...this.state, ...changes }
    this.listeners.forEach((listener) => listener())
  }

  /**
   * Fetch and decode every source. One that cannot be fetched or decoded is left out and
   * named in `failed`; only when none loads is the player in error. A later call replaces
   * an earlier one still loading.
   */
  async load(sources: Source[], selectedId?: string): Promise<void> {
    const loadId = ++this.loadId
    this.halt()
    this.offset = 0
    this.held = false
    this.buffers = []
    this.padded = []
    if (sources.length === 0) {
      this.set({ ...EMPTY, matched: this.state.matched })
      return
    }
    this.set({ ...EMPTY, matched: this.state.matched, status: 'loading' })
    this.ctx ??= this.makeContext()
    const ctx = this.ctx
    const outcomes = await Promise.allSettled(
      sources.map(async (source) => {
        const response = await this.fetcher(source.url)
        if (!response.ok) throw new Error(response.status === 404 ? 'its file is missing' : `HTTP ${response.status}`)
        return ctx.decodeAudioData(await response.arrayBuffer())
      }),
    )
    if (loadId !== this.loadId) return
    const loaded: Source[] = []
    const buffers: AudioBuffer[] = []
    const failed: Failed[] = []
    outcomes.forEach((outcome, index) => {
      if (outcome.status === 'fulfilled') {
        loaded.push(sources[index])
        buffers.push(outcome.value)
      } else {
        failed.push({ label: sources[index].label, reason: why(outcome.reason) })
      }
    })
    if (loaded.length === 0) {
      const reasons = failed.map((miss) => `${miss.label}: ${miss.reason}`).join('; ')
      this.set({ status: 'error', error: `Could not load the audio. ${reasons}.`, failed })
      return
    }
    this.buffers = buffers
    this.set({
      status: 'ready',
      sources: loaded,
      failed,
      duration: Math.max(...buffers.map((buffer) => buffer.duration)),
      active: Math.max(0, loaded.findIndex((source) => source.id === selectedId)),
    })
  }

  /** The slots as shown: shuffled during a blind test, otherwise as loaded. */
  order(): number[] {
    return this.state.blind?.order ?? this.state.sources.map((_, index) => index)
  }

  gain(index: number): number {
    return gainFor(this.state.sources, index, this.state.matched || this.state.blind !== null)
  }

  position(): number {
    if (!this.state.playing || this.held || this.ctx === null) return this.offset
    // Playback is scheduled a moment ahead; until it starts the playhead has not moved.
    const run = this.offset + Math.max(0, this.ctx.currentTime - this.startedAt)
    return wrap(run, this.state.loop, this.state.duration)
  }

  /** Call once a frame while visible: stops cleanly when the track runs out. */
  settle(): void {
    const { playing, loop, duration } = this.state
    if (playing && !this.held && !loop && this.position() >= duration) {
      this.halt()
      this.offset = duration
      this.set({ playing: false })
    }
  }

  /**
   * Start playing. A browser can take a moment to start its audio context, and a second
   * call in that moment does nothing: two sets of voices would play at once, and only the
   * later set could be stopped.
   */
  async play(): Promise<void> {
    const ctx = this.ctx
    if (this.state.playing || this.starting || this.buffers.length === 0 || ctx === null) return
    const loadId = this.loadId
    this.starting = true
    try {
      await ctx.resume()
    } finally {
      this.starting = false
    }
    // What was to be played may have been replaced, or the player closed, in the meantime.
    if (loadId !== this.loadId) return
    if (this.offset >= this.state.duration - 0.01) this.offset = this.state.loop?.[0] ?? 0
    this.start()
    this.set({ playing: true })
  }

  pause(): void {
    if (!this.state.playing) return
    this.offset = this.position()
    this.held = false
    this.halt()
    this.set({ playing: false })
  }

  toggle(): void {
    if (this.state.playing) this.pause()
    else void this.play()
  }

  /** Move the playhead. While playing, every version starts again from the new place. */
  seek(seconds: number): void {
    this.scrub(seconds)
    this.release()
  }

  /**
   * Move the playhead without sound, as a drag does many times a second. Playback stays
   * on and is silent until `release`.
   */
  scrub(seconds: number): void {
    if (this.state.playing && !this.held) {
      this.halt()
      this.held = true
    }
    this.offset = Math.max(0, Math.min(seconds, this.state.duration))
    this.set({})
  }

  /** End a drag: playback picks up from where the playhead was left. */
  release(): void {
    if (!this.held) return
    this.held = false
    if (this.state.playing) this.start()
  }

  select(index: number): void {
    if (index < 0 || index >= this.state.sources.length) return
    this.set({ active: index })
    this.applyGains()
  }

  setMatched(matched: boolean): void {
    this.set({ matched })
    this.applyGains()
  }

  /** Loop between two times; `end` null runs to the finish; `start` null clears the loop. */
  setLoop(start: number | null, end: number | null): void {
    const position = this.position()
    this.halt()
    const loop = loopFrom(start, end, this.state.duration)
    this.offset = loop ? Math.max(loop[0], Math.min(position, loop[1] - 0.01)) : position
    this.set({ loop })
    if (this.state.playing && !this.held) this.start()
  }

  startBlind(): void {
    if (this.state.sources.length < 2 || this.state.sources.length > LETTERS.length) return
    const order = shuffled(this.state.sources.length, this.random)
    this.set({ blind: { order, ranking: [], revealed: false }, active: order[0] })
    this.applyGains()
  }

  endBlind(): void {
    this.set({ blind: null })
    this.applyGains()
  }

  /** Put a source next in the ranking, or take it out if it is already ranked. */
  rank(index: number): void {
    const blind = this.state.blind
    if (blind === null || blind.revealed) return
    const ranking = blind.ranking.includes(index)
      ? blind.ranking.filter((ranked) => ranked !== index)
      : [...blind.ranking, index]
    this.set({ blind: { ...blind, ranking } })
  }

  /** Show which was which. Returns the result to save, or null if not everything is ranked. */
  reveal(track: string): BlindResult | null {
    const { blind, sources } = this.state
    if (blind === null || blind.revealed || blind.ranking.length !== sources.length) return null
    this.set({ blind: { ...blind, revealed: true } })
    return blindResult(track, sources, blind.order, blind.ranking)
  }

  /** Waveform of one source as `bins` peak heights from 0 to 1. */
  peaks(index: number, bins: number): number[] {
    const buffer = this.buffers[index]
    if (buffer === undefined) return []
    const channels = Array.from({ length: buffer.numberOfChannels }, (_, c) => buffer.getChannelData(c))
    return peaks(channels, bins)
  }

  dispose(): void {
    this.loadId++
    this.halt()
    this.listeners.clear()
    void this.ctx?.close()
    this.ctx = null
  }

  private level(index: number): number {
    return index === this.state.active ? this.gain(index) : 0
  }

  /** Crossfade the running voices to the selected one. */
  private applyGains(): void {
    if (this.voices.length === 0 || this.ctx === null) return
    const now = this.ctx.currentTime
    this.voices.forEach(({ gain }, index) => {
      gain.gain.cancelScheduledValues(now)
      gain.gain.setValueAtTime(gain.gain.value, now)
      gain.gain.linearRampToValueAtTime(this.level(index), now + FADE_S)
    })
  }

  /**
   * The audio one version plays. Inside a loop that ends after a shorter version does, that
   * version gets silence up to the longest one's end: a node cannot loop past the end of
   * its buffer, and would otherwise loop on a clock of its own.
   */
  private audio(index: number, ctx: AudioContext): AudioBuffer {
    const buffer = this.buffers[index]
    const loop = this.state.loop
    if (loop === null || loop[1] <= buffer.duration) return buffer
    let padded = this.padded[index]
    if (padded === undefined) {
      const frames = Math.ceil(this.state.duration * buffer.sampleRate)
      padded = ctx.createBuffer(buffer.numberOfChannels, frames, buffer.sampleRate)
      for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
        padded.copyToChannel(buffer.getChannelData(channel), channel)
      }
      this.padded[index] = padded
    }
    return padded
  }

  private start(): void {
    const ctx = this.ctx
    if (ctx === null) return
    // Never two sets at once: one that is still running here is stopped first.
    this.halt()
    const loop = this.state.loop
    const when = ctx.currentTime + START_DELAY_S
    this.voices = this.buffers.map((_, index) => {
      const node = ctx.createBufferSource()
      const gain = ctx.createGain()
      const audio = this.audio(index, ctx)
      node.buffer = audio
      if (loop) {
        node.loop = true
        node.loopStart = loop[0]
        node.loopEnd = loop[1]
      }
      node.connect(gain).connect(ctx.destination)
      // Silent at the start, then up to its level over the fade.
      gain.gain.setValueAtTime(0, when)
      gain.gain.linearRampToValueAtTime(this.level(index), when + FADE_S)
      node.start(when, Math.min(this.offset, audio.duration))
      return { node, gain }
    })
    this.startedAt = when
  }

  /** Fade the running voices out and stop them. They are let go once they have ended. */
  private halt(): void {
    const now = this.ctx?.currentTime ?? 0
    this.voices.forEach(({ node, gain }) => {
      const drop = () => {
        node.disconnect()
        gain.disconnect()
      }
      gain.gain.cancelScheduledValues(now)
      gain.gain.setValueAtTime(gain.gain.value, now)
      gain.gain.linearRampToValueAtTime(0, now + FADE_S)
      node.onended = drop
      try {
        node.stop(now + FADE_S)
      } catch {
        // A node that never started throws on stop; there is nothing to stop.
        drop()
      }
    })
    this.voices = []
  }
}

// The arithmetic of the player, kept apart from Web Audio so it can be tested as numbers.

/** One letter per slot of a blind test. Compare can hold a dozen versions or more. */
export const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

export interface Level {
  /** Integrated loudness of the file, in LUFS. */
  lufs: number
  /** Extra gain for this source alone, in dB. */
  gain_db?: number
}

/**
 * Linear gain for one source. With matching on, every source is turned down to the
 * quietest one, so nothing is boosted and nothing can clip.
 */
export function gainFor(levels: Level[], index: number, matched: boolean): number {
  let db = levels[index].gain_db ?? 0
  if (matched) db += Math.min(...levels.map((level) => level.lufs)) - levels[index].lufs
  return Math.pow(10, db / 20)
}

/** Where the playhead is, given how long it has run, a loop and the track's length. */
export function wrap(position: number, loop: [number, number] | null, duration: number): number {
  if (loop && position >= loop[1]) {
    return loop[0] + ((position - loop[0]) % (loop[1] - loop[0]))
  }
  return Math.min(position, duration)
}

/** A loop from two marks, or null when they do not make one. An open end runs to the finish. */
export function loopFrom(
  start: number | null,
  end: number | null,
  duration: number,
): [number, number] | null {
  if (start === null) return null
  if (end === null) return [start, duration]
  return end - start > 0.05 ? [start, end] : null
}

/** 0..count-1 in a random order (Fisher-Yates). */
export function shuffled(count: number, random: () => number = Math.random): number[] {
  const order = Array.from({ length: count }, (_, i) => i)
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1))
    ;[order[i], order[j]] = [order[j], order[i]]
  }
  return order
}

export interface BlindResult {
  track: string
  candidates: { id: string; label: string }[]
  /** Blind letters, best first. */
  ranking: string[]
  /** Blind letter to the id it stood for. */
  revealed: Record<string, string>
}

/**
 * What a finished blind test records. `order[slot]` is the source shown in that slot;
 * `ranking` lists source indexes, best first.
 */
export function blindResult(
  track: string,
  sources: { id: string; label: string }[],
  order: number[],
  ranking: number[],
): BlindResult {
  const letter = (index: number) => LETTERS[order.indexOf(index)]
  return {
    track,
    candidates: sources.map(({ id, label }) => ({ id, label })),
    ranking: ranking.map(letter),
    revealed: Object.fromEntries(sources.map((source, index) => [letter(index), source.id])),
  }
}

/** The loudest sample in each of `bins` equal slices, across channels, from 0 to 1. */
export function peaks(channels: Float32Array[], bins: number): number[] {
  const length = channels[0]?.length ?? 0
  const out = new Array<number>(bins).fill(0)
  if (length === 0) return out
  const step = length / bins
  // A stride keeps long files fast; at 4 samples it still catches every transient's body.
  const stride = Math.max(1, Math.floor(step / 256))
  for (const channel of channels) {
    for (let bin = 0; bin < bins; bin++) {
      const end = Math.min(length, Math.floor((bin + 1) * step))
      let peak = out[bin]
      for (let i = Math.floor(bin * step); i < end; i += stride) {
        const value = Math.abs(channel[i])
        if (value > peak) peak = value
      }
      out[bin] = peak
    }
  }
  return out.map((value) => Math.min(1, value))
}

export function clock(seconds: number, tenths = false): string {
  const safe = Math.max(0, seconds)
  const whole = `${Math.floor(safe / 60)}:${String(Math.floor(safe % 60)).padStart(2, '0')}`
  return tenths ? `${whole}.${Math.floor((safe * 10) % 10)}` : whole
}

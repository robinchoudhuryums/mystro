import { expect, test, vi } from 'vitest'
import { finished, followJob } from '../api/jobs'
import type { Job } from '../api/types'

const job = (changes: Partial<Job<{ n: number }>>): Job<{ n: number }> => ({
  id: 'j1',
  kind: 'test',
  title: 'Test',
  created_at: '2026-01-01T00:00:00.000Z',
  state: 'running',
  stage: '',
  fraction: 0,
  result: null,
  error: null,
  finished_at: null,
  stopping: false,
  ...changes,
})

function fakeSource() {
  const source = {
    url: '',
    closed: false,
    onmessage: null as ((event: MessageEvent) => void) | null,
    onerror: null as ((event: Event) => void) | null,
    close() {
      source.closed = true
    },
    send(state: Job<{ n: number }>) {
      source.onmessage?.({ data: JSON.stringify(state) } as MessageEvent)
    },
  }
  return source
}

test('a job is followed until it finishes, then the stream is closed', () => {
  const source = fakeSource()
  const seen: Job<{ n: number }>[] = []
  const lost = vi.fn()
  followJob<{ n: number }>('j1', (next) => seen.push(next), lost, (url) => {
    source.url = url
    return source
  })
  expect(source.url).toBe('/api/jobs/j1/events')

  source.send(job({ stage: 'Measuring it', fraction: 0.4 }))
  expect(source.closed).toBe(false)
  source.send(job({ state: 'done', fraction: 1, result: { n: 2 } }))

  expect(seen.map((state) => state.state)).toEqual(['running', 'done'])
  expect(seen[1].result).toEqual({ n: 2 })
  expect(source.closed).toBe(true)
  expect(lost).not.toHaveBeenCalled()
})

test('a dropped stream is reported and not retried', () => {
  const source = fakeSource()
  const lost = vi.fn()
  followJob('j1', () => undefined, lost, () => source)
  source.onerror?.(new Event('error'))
  expect(lost).toHaveBeenCalledOnce()
  expect(source.closed).toBe(true)
})

test('stopping closes the stream', () => {
  const source = fakeSource()
  const stop = followJob('j1', () => undefined, () => undefined, () => source)
  stop()
  expect(source.closed).toBe(true)
})

test('done, failed and cancelled count as finished', () => {
  const states: Job['state'][] = ['queued', 'running', 'done', 'failed', 'cancelled']
  expect(states.map((state) => finished(job({ state })))).toEqual([false, false, true, true, true])
})

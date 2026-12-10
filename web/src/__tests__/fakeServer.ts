// A stand-in for the app's server: canned replies to fetch, and jobs that finish by themselves.

import { vi } from 'vitest'
import type { Job } from '../api/types'

export interface Call {
  method: string
  url: string
  body: unknown
}

type Reply = (call: Call) => unknown

export function job(id: string, state: Job['state'] = 'queued', result: unknown = null): Job {
  return { id, kind: 'k', title: 't', created_at: '2026-12-01T00:00:00Z', state, stage: '', fraction: 0, result, error: null, finished_at: null, stopping: false }
}

export const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * Answer every request with `reply`, which throws for a request that should fail. A job that
 * is followed finishes after a moment with the result in `results`; one named in `dropped`
 * loses its stream instead, as when the connection goes while the job runs on, and one
 * named in `cancelled` ends as cancelled, with no result.
 */
export function fakeServer(reply: Reply, results: Record<string, unknown> = {}, dropped: string[] = [], cancelled: string[] = []) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : init?.body
      const call = { method: init?.method ?? 'GET', url, body }
      calls.push(call)
      try {
        return new Response(JSON.stringify(reply(call)), { status: 200 })
      } catch (error) {
        return new Response(JSON.stringify({ detail: (error as Error).message }), { status: 422 })
      }
    }),
  )
  vi.stubGlobal(
    'EventSource',
    class {
      onmessage: ((event: { data: string }) => void) | null = null
      onerror: (() => void) | null = null
      closed = false
      constructor(url: string) {
        const id = url.split('/')[3]
        setTimeout(() => {
          if (this.closed) return
          if (dropped.includes(id)) this.onerror?.()
          else if (cancelled.includes(id)) this.onmessage?.({ data: JSON.stringify(job(id, 'cancelled')) })
          else this.onmessage?.({ data: JSON.stringify(job(id, 'done', results[id])) })
        }, 10)
      }
      close() {
        this.closed = true
      }
    },
  )
  return calls
}

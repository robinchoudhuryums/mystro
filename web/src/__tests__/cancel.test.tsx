import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/client'
import { useJob } from '../api/jobs'
import type { Job } from '../api/types'
import { Progress } from '../ui/Progress'
import { job } from './fakeServer'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

interface Call {
  method: string
  url: string
}

/** A server whose job says only what the test tells it to, and which can refuse a cancel. */
function server(refuse = false) {
  const calls: Call[] = []
  const stream: { tell: (state: Job) => void } = { tell: () => undefined }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ method: init?.method ?? 'GET', url })
      if (url.endsWith('/cancel') && refuse) return new Response(JSON.stringify({ detail: 'no job j1' }), { status: 404 })
      return new Response(JSON.stringify(job('j1')), { status: 200 })
    }),
  )
  vi.stubGlobal(
    'EventSource',
    class {
      onmessage: ((event: { data: string }) => void) | null = null
      onerror: (() => void) | null = null
      constructor() {
        stream.tell = (state) => act(() => this.onmessage?.({ data: JSON.stringify(state) }))
      }
      close() {}
    },
  )
  return { calls, tell: (changes: Partial<Job>) => stream.tell({ ...job('j1', 'running'), ...changes }) }
}

function Screen() {
  const work = useJob<{ n: number }>()
  return (
    <>
      <button onClick={() => work.start(() => api.post<Job<{ n: number }>>('/api/work'))}>Start</button>
      <Progress of={work} />
      {work.error && <p role="alert">{work.error}</p>}
      {work.job?.result && <p>Result {work.job.result.n}</p>}
    </>
  )
}

async function started() {
  render(<Screen />)
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
  // Until the server has answered there is no job to name, so nothing to cancel.
  expect(screen.getByRole('status').textContent).toContain('Sending')
  expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
  return screen.findByRole('button', { name: 'Cancel' })
}

test('a running job is asked to stop, says it is stopping, and ends as cancelled and not as an error', async () => {
  const { calls, tell } = server()
  const cancel = await started()
  tell({ stage: 'Matching to the reference', fraction: 0.35 })
  expect(screen.getByRole('status').textContent).toBe('Matching to the reference35%')

  fireEvent.click(cancel)
  expect(calls.at(-1)).toEqual({ method: 'POST', url: '/api/jobs/j1/cancel' })
  expect(screen.getByRole('status').textContent).toContain('Stopping after: Matching to the reference')
  expect((screen.getByRole('button', { name: 'Cancel' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/It stops when this stage is done, or finishes if this is the last one/)).toBeTruthy()

  // The server's own word for it keeps the page saying so, also after a reload of the state.
  tell({ stage: 'Matching to the reference', fraction: 0.35, stopping: true })
  expect(screen.getByRole('status').textContent).toContain('Stopping after: Matching to the reference')

  tell({ state: 'cancelled', stage: 'Matching to the reference', fraction: 0.35 })
  expect(screen.getByRole('status').textContent).toBe('Cancelled after “Matching to the reference”. Nothing half-made is left; what was already whole is kept.')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
  expect(calls.filter((call) => call.url.endsWith('/cancel'))).toHaveLength(1)
})

test('a job that was still waiting is cancelled before it started', async () => {
  const { tell } = server()
  const cancel = await started()
  expect(screen.getByRole('status').textContent).toContain('Waiting for the job before it')
  fireEvent.click(cancel)
  // Nothing is under way, so there is no stage to wait for and nothing to explain.
  expect(screen.getByRole('status').textContent).toContain('Waiting for the job before it')
  expect(screen.queryByText(/It stops when this stage is done/)).toBeNull()
  tell({ state: 'cancelled' })
  expect(screen.getByRole('status').textContent).toBe('Cancelled before it started.')
})

test('a job in its last stage finishes although it was asked to stop', async () => {
  const { tell } = server()
  fireEvent.click(await started())
  tell({ stage: 'Separating', fraction: 0.1, stopping: true })
  tell({ state: 'done', fraction: 1, result: { n: 4 } })
  expect(screen.getByText('Result 4')).toBeTruthy()
  expect(screen.queryByRole('status')).toBeNull()
})

test('a cancel that could not be asked says so and can be tried again', async () => {
  const { tell } = server(true)
  const cancel = await started()
  tell({ stage: 'Exporting', fraction: 0.75 })
  await act(async () => {
    fireEvent.click(cancel)
    await Promise.resolve()
  })
  expect((await screen.findByRole('alert')).textContent).toBe('Could not cancel: no job j1')
  expect(screen.getByRole('status').textContent).toBe('Exporting75%')
  expect((screen.getByRole('button', { name: 'Cancel' }) as HTMLButtonElement).disabled).toBe(false)
})

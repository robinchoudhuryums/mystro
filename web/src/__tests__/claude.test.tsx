import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { NotesQuote } from '../api/types'
import { AskClaude } from '../ui/AskClaude'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const quote: NotesQuote = {
  model: 'claude-haiku-5-5',
  input_tokens: 4200,
  cost_usd: 0.012,
  spent_this_month_usd: 0,
  cap_usd: 5,
  over_cap: false,
  key_status: 'ANTHROPIC_API_KEY environment variable',
  payload: '{"track": {"title": "loop"}}',
  payload_hash: 'abc123',
}

function fakeServer() {
  const posts: { url: string; body: Record<string, unknown> }[] = []
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    posts.push({ url, body: JSON.parse(init?.body as string) as Record<string, unknown> })
    const queued = { id: 'j1', kind: 'mix-notes', title: 'Notes', state: 'queued', result: null, error: null }
    const reply = url.endsWith('/preview') ? quote : queued
    return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetcher)
  vi.stubGlobal(
    'EventSource',
    class {
      close() {}
    },
  )
  return posts
}

test('a request to Claude is previewed first, and the send names the preview it follows', async () => {
  const posts = fakeServer()
  render(
    <AskClaude<{ body: string }> previewUrl="/api/x/preview" sendUrl="/api/x" request={{ model: 'claude-haiku-5-5' }} stale="a" stored={null}>
      {(written) => <p>{written.body}</p>}
    </AskClaude>,
  )
  expect(screen.queryByRole('button', { name: /^Send/ })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'See what would be sent' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Send these numbers' }))
  await vi.waitFor(() => expect(posts).toHaveLength(2))

  expect(posts[0]).toEqual({ url: '/api/x/preview', body: { model: 'claude-haiku-5-5' } })
  expect(posts[1]).toEqual({ url: '/api/x', body: { model: 'claude-haiku-5-5', force: false, previewed: 'abc123' } })
})

test('a preview made for another request does not allow a send', async () => {
  fakeServer()
  const ask = (stale: string) => (
    <AskClaude<{ body: string }> previewUrl="/api/x/preview" sendUrl="/api/x" request={{ model: stale }} stale={stale} stored={null}>
      {(written) => <p>{written.body}</p>}
    </AskClaude>
  )
  const view = render(ask('a'))
  fireEvent.click(screen.getByRole('button', { name: 'See what would be sent' }))
  await screen.findByRole('button', { name: 'Send these numbers' })

  view.rerender(ask('b'))
  expect(screen.queryByRole('button', { name: /^Send/ })).toBeNull()
})

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { NoRun } from '../run/NoRun'
import { Compare } from '../screens/Compare'
import { Master } from '../screens/Master'
import { Shell } from '../shell/Shell'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const DOWN = 'MasterBench is not answering. Is `masterbench ui` still running?'

/** A server that is not there: every request fails the way a refused connection does. */
function serverDown() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    }),
  )
}

function Broken(): never {
  throw new Error('page.run is undefined')
}

function Elsewhere() {
  const navigate = useNavigate()
  return <button onClick={() => navigate('/fine')}>Go on</button>
}

function app(at: string) {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/" element={<Master />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/broken" element={<Broken />} />
          <Route path="/fine" element={<p>All well here</p>} />
        </Route>
      </Routes>
      <Elsewhere />
    </MemoryRouter>,
  )
}

test('with the server gone, a screen says so instead of loading for ever', async () => {
  serverDown()
  app('/')
  const said = await screen.findAllByRole('alert')
  expect(said.map((alert) => alert.textContent)).toEqual([DOWN, DOWN])
  expect(screen.queryByText('Loading')).toBeNull()
  expect(screen.queryByText(/Nothing yet/)).toBeNull()
})

test('a screen that needs a run does not claim there are none when the list could not be read', async () => {
  serverDown()
  app('/compare')
  expect(await screen.findByText('The runs could not be read.')).toBeTruthy()
  expect(screen.queryByText('Nothing to compare yet.')).toBeNull()

  cleanup()
  render(
    <MemoryRouter>
      <NoRun title="Nothing to compare yet." />
    </MemoryRouter>,
  )
  expect(screen.getByText('Nothing to compare yet.')).toBeTruthy()
})

test('a screen that throws while rendering is contained, and the next screen starts clean', async () => {
  serverDown()
  vi.spyOn(console, 'error').mockImplementation(() => undefined)
  app('/broken')
  expect(screen.getByText('This screen stopped working.')).toBeTruthy()
  expect(screen.getAllByRole('alert').some((alert) => alert.textContent === 'page.run is undefined')).toBe(true)
  expect(screen.getByRole('navigation', { name: 'Sections' })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'Go on' }))
  expect(await screen.findByText('All well here')).toBeTruthy()
  expect(screen.queryByText('This screen stopped working.')).toBeNull()
})

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import type { Session } from '../api/types'
import { Install } from '../screens/Settings'
import { Nav } from '../shell/Nav'
import { meter } from '../shell/meter'
import { sectionAt, sections } from '../shell/sections'
import { SessionContext } from '../shell/sessionContext'
import { Shell } from '../shell/Shell'
import { apply, follow, resolve } from '../theme'
import { fakeServer, job } from './fakeServer'

afterEach(cleanup)

const session = (changes: Partial<Session> = {}): Session => ({
  id: 's1',
  minutes: 32,
  calibrated: true,
  minutes_since_break: 32,
  break_interval_min: 50,
  break_due: false,
  spl_target_db: 78,
  ...changes,
})

function renderNav(at: string, current: Session | null) {
  const state = { session: current, problem: null, markCalibrated: async () => undefined, tookBreak: async () => undefined }
  return render(
    <MemoryRouter initialEntries={[at]}>
      <SessionContext.Provider value={state}>
        <Nav />
      </SessionContext.Provider>
    </MemoryRouter>,
  )
}

test('the session readout counts up to the next break', () => {
  expect(meter(session())).toEqual({ clock: '00:32', lit: 12, caption: 'Break in 18 min', level: 'Calibrated' })
  expect(meter(session({ minutes: 125.4, minutes_since_break: 49.6, calibrated: false }))).toEqual({
    clock: '02:05',
    lit: 19,
    caption: 'Break in 1 min',
    level: 'Level not set',
  })
  const due = meter(session({ minutes_since_break: 61, break_due: true }))
  expect([due.lit, due.caption]).toEqual([20, 'Break due'])
})

test('the nav lists every section in order and marks the current one', () => {
  renderNav('/compare', session())
  const nav = screen.getByRole('navigation', { name: 'Sections' })
  const links = Array.from(nav.querySelectorAll('a[href]')).filter((a) => a.getAttribute('aria-label') === null)
  expect(links.map((a) => a.textContent)).toEqual(sections.map((s, i) => `${String(i + 1).padStart(2, '0')}${s.label}`))
  expect(screen.getByRole('link', { name: /Compare/ }).getAttribute('aria-current')).toBe('page')
  expect(screen.getByRole('link', { name: /Master/ }).getAttribute('aria-current')).toBeNull()
  expect(screen.getByRole('link', { name: 'Listening session' }).getAttribute('href')).toBe('/settings#listening')
  expect(screen.getByText('Break in 18 min')).toBeTruthy()
})

test('the theme follows the system only when asked to', () => {
  expect(resolve('night', true)).toBe('night')
  expect(resolve('day', false)).toBe('day')
  expect(resolve('system', true)).toBe('day')
  expect(resolve('system', false)).toBe('night')
})

test('following the system reaches the page on any screen, and only when asked to', () => {
  let light = false
  let changed: (() => void) | undefined
  vi.stubGlobal('matchMedia', () => ({
    get matches() {
      return light
    },
    addEventListener: (_: string, listener: () => void) => {
      changed = listener
    },
    removeEventListener: () => {
      changed = undefined
    },
  }))
  const theme = () => document.documentElement.dataset.theme

  localStorage.setItem('masterbench.theme', 'system')
  apply('system')
  const stop = follow()
  expect(theme()).toBe('night')
  light = true
  changed?.()
  expect(theme()).toBe('day')

  // A theme picked by hand stays, whatever the system does.
  localStorage.setItem('masterbench.theme', 'night')
  apply('night')
  changed?.()
  expect(theme()).toBe('night')

  stop()
  expect(changed).toBeUndefined()
  localStorage.removeItem('masterbench.theme')
  vi.unstubAllGlobals()
})

test('a screen change names the screen in the title and moves focus to it', async () => {
  vi.stubGlobal('fetch', async () => new Response('{}', { status: 503 }))
  expect([sectionAt('/').label, sectionAt('/vocal/mix').label, sectionAt('/nowhere').label]).toEqual(['Master', 'Vocal', 'Master'])

  render(
    <MemoryRouter initialEntries={['/compare']}>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/compare" element={<h1>Compare here</h1>} />
          <Route path="/library" element={<h1>Library here</h1>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
  const main = screen.getByRole('main')
  expect(document.title).toBe('Compare · MasterBench')
  // The first screen is the browser's to announce; focus is left alone.
  expect(document.activeElement).not.toBe(main)

  await act(async () => {
    fireEvent.click(screen.getByRole('link', { name: /Library/ }))
  })
  expect(screen.getByText('Library here')).toBeTruthy()
  expect(document.title).toBe('Library · MasterBench')
  expect(document.activeElement).toBe(main)
  expect(main.getAttribute('aria-label')).toBe('Library')
  vi.unstubAllGlobals()
})


test('the install check shows a row for each piece, with what to do where one fails', async () => {
  const checks = [
    { name: 'analysis', label: 'Analysis', state: 'pass', found: 'a test loop measured -19.7 LUFS', fix: '' },
    { name: 'encoders', label: 'Encoders for the previews', state: 'fail', found: 'this ffmpeg has no libvorbis', fix: 'brew install ffmpeg-full' },
    { name: 'plugins', label: 'Plugins', state: 'skipped', found: 'no VST3 or AU plugin', fix: '' },
  ]
  const system = { version: '0.1.0', data_root: '/data', synced: false, genres: [], default_genre: null, targets: { lufs: -14, true_peak_dbtp: -1 } }
  fakeServer(
    ({ method, url }) => {
      if (url === '/api/system') return system
      if (method === 'POST' && url === '/api/system/check') return job('j1')
      throw new Error(`unexpected ${method} ${url}`)
    },
    { j1: { checks, failed: true } },
  )
  render(<Install />)
  await screen.findByText('/data')
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Check this install' }))
  })
  const list = await screen.findByRole('list', { name: 'What the check found' })
  const rows = Array.from(list.querySelectorAll('li'))
  expect(rows.map((row) => row.dataset.state)).toEqual(['pass', 'fail', 'skipped'])
  expect(rows.map((row) => row.querySelector('.label')?.textContent)).toEqual(['Works', 'Fails', 'Skipped'])
  expect(rows[1].textContent).toContain('this ffmpeg has no libvorbis')
  expect(rows[1].textContent).toContain('To do: brew install ffmpeg-full')
  expect(rows[0].textContent).not.toContain('To do')
  // One failing row is enough for the panel to say so.
  expect(screen.getByText('Needs attention')).toBeTruthy()
  vi.unstubAllGlobals()
})

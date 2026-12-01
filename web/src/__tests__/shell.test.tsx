import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test } from 'vitest'
import type { Session } from '../api/types'
import { Nav } from '../shell/Nav'
import { meter } from '../shell/meter'
import { sections } from '../shell/sections'
import { SessionContext } from '../shell/sessionContext'
import { resolve } from '../theme'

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

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'

export type Theme = 'night' | 'day'
export type ThemeChoice = Theme | 'system'

const KEY = 'masterbench.theme'
const LIGHT = '(prefers-color-scheme: light)'

export function resolve(choice: ThemeChoice, systemIsLight: boolean): Theme {
  if (choice === 'system') return systemIsLight ? 'day' : 'night'
  return choice
}

export function stored(): ThemeChoice {
  try {
    const value = localStorage.getItem(KEY)
    return value === 'day' || value === 'system' ? value : 'night'
  } catch {
    return 'night'
  }
}

function systemIsLight(): boolean {
  return typeof matchMedia === 'function' && matchMedia(LIGHT).matches
}

function watchSystem(changed: () => void): () => void {
  if (typeof matchMedia !== 'function') return () => undefined
  const media = matchMedia(LIGHT)
  media.addEventListener('change', changed)
  return () => media.removeEventListener('change', changed)
}

/** Set the page's theme. Called once before the first paint, then on every change. */
export function apply(choice: ThemeChoice): void {
  document.documentElement.dataset.theme = resolve(choice, systemIsLight())
}

/**
 * Keep the page in step with the system while the choice is to follow it, on whatever
 * screen is open. Called once at start; returns how to stop.
 */
export function follow(): () => void {
  return watchSystem(() => apply(stored()))
}

export function useTheme(): { choice: ThemeChoice; theme: Theme; choose: (c: ThemeChoice) => void } {
  const [choice, setChoice] = useState<ThemeChoice>(stored)
  const light = useSyncExternalStore(watchSystem, systemIsLight)
  const theme = resolve(choice, light)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const choose = useCallback((next: ThemeChoice) => {
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // Private windows may refuse storage; the choice then lasts for this visit.
    }
    setChoice(next)
  }, [])

  return { choice, theme, choose }
}

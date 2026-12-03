import { useEffect, useRef } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { ErrorBoundary } from '../ui/ErrorBoundary'
import { Nav } from './Nav'
import { sectionAt } from './sections'
import styles from './Shell.module.css'
import { useSession } from './sessionContext'
import { SessionProvider } from './SessionProvider'

/** Said on every screen while the server is not answering, whatever the screen was loading. */
function Trouble() {
  const { problem } = useSession()
  return problem ? (
    <p role="alert" className={styles.trouble}>
      {problem}
    </p>
  ) : null
}

export function Shell() {
  const { pathname } = useLocation()
  const { label } = sectionAt(pathname)
  const main = useRef<HTMLElement>(null)
  const shown = useRef(pathname)

  // A screen change is otherwise silent: the tab keeps its title, and the keyboard and a
  // screen reader stay on the link that was followed. Not on the first screen, which the
  // browser announces by itself.
  useEffect(() => {
    document.title = `${label} · MasterBench`
    if (shown.current === pathname) return
    shown.current = pathname
    main.current?.focus({ preventScroll: true })
  }, [pathname, label])

  return (
    <SessionProvider>
      <div className={styles.shell}>
        <Nav />
        <main ref={main} tabIndex={-1} aria-label={label} className={styles.main}>
          <Trouble />
          <ErrorBoundary key={pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
    </SessionProvider>
  )
}

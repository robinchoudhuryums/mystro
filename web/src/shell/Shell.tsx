import { Outlet, useLocation } from 'react-router-dom'
import { ErrorBoundary } from '../ui/ErrorBoundary'
import { Nav } from './Nav'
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
  return (
    <SessionProvider>
      <div className={styles.shell}>
        <Nav />
        <main className={styles.main}>
          <Trouble />
          <ErrorBoundary key={pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
    </SessionProvider>
  )
}

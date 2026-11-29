import { Outlet } from 'react-router-dom'
import { Nav } from './Nav'
import styles from './Shell.module.css'
import { SessionProvider } from './SessionProvider'

export function Shell() {
  return (
    <SessionProvider>
      <div className={styles.shell}>
        <Nav />
        <main className={styles.main}>
          <Outlet />
        </main>
      </div>
    </SessionProvider>
  )
}

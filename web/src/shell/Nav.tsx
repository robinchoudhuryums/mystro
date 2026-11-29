import { Link, NavLink } from 'react-router-dom'
import { Segments } from '../ui/Segments'
import styles from './Nav.module.css'
import { sections } from './sections'
import { SEGMENTS, meter } from './meter'
import { useSession } from './sessionContext'

function SessionReadout() {
  const { session } = useSession()
  if (session === null) return <div className={styles.session} />
  const reading = meter(session)
  return (
    <Link to="/settings#listening" className={styles.session} aria-label="Listening session">
      <span className={styles.sessionRow}>
        <span>Session</span>
        <span>{reading.level}</span>
      </span>
      <span className={styles.clock}>{reading.clock}</span>
      <Segments count={SEGMENTS} lit={reading.lit} tone={session.break_due ? 'warn' : 'mark'} />
      <span className={session.break_due ? styles.due : undefined}>{reading.caption}</span>
    </Link>
  )
}

export function Nav() {
  return (
    <nav aria-label="Sections" className={styles.nav}>
      <div className={styles.brand}>
        <span aria-hidden="true" className={styles.logo}>
          <span style={{ height: 8 }} />
          <span style={{ height: 20 }} />
          <span style={{ height: 13 }} />
          <span style={{ height: 5 }} className={styles.logoOff} />
        </span>
        <span className={styles.name}>MasterBench</span>
      </div>
      <div className={styles.links}>
        {sections.map((section, index) => (
          <NavLink key={section.path} to={section.path} end={section.path === '/'} className={styles.link}>
            <span className={styles.number}>{String(index + 1).padStart(2, '0')}</span>
            {section.label}
            <span aria-hidden="true" className={styles.here} />
          </NavLink>
        ))}
      </div>
      <SessionReadout />
    </nav>
  )
}

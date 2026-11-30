import { NavLink } from 'react-router-dom'
import styles from './Tabs.module.css'

/** The two halves of the Vocal section. */
export function VocalTabs() {
  return (
    <div className={styles.tabs}>
      <NavLink to="/vocal" end>
        Tune
      </NavLink>
      <NavLink to="/vocal/mix">Vocal Mix</NavLink>
    </div>
  )
}

import type { ReactNode } from 'react'
import styles from './ScreenHeader.module.css'

interface Props {
  /** Facts about what is on screen, in the order a meter bridge would show them. */
  meta: string[]
  title: string
  lede: string
  actions?: ReactNode
}

export function ScreenHeader({ meta, title, lede, actions }: Props) {
  return (
    <header className={styles.header}>
      <div className={styles.text}>
        <div className="label">{meta.join(' / ')}</div>
        <h1 className={styles.title}>{title}</h1>
        <p className={styles.lede}>{lede}</p>
      </div>
      {actions && <div className={styles.actions}>{actions}</div>}
    </header>
  )
}

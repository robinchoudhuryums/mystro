import type { ReactNode } from 'react'
import styles from './Panel.module.css'

export type Tone = 'plain' | 'accent' | 'verse' | 'hook' | 'intro' | 'empty'

interface Props {
  title?: string
  /** Short readout at the right of the title bar. */
  status?: ReactNode
  tone?: Tone
  /** Corner ticks, for the one panel a screen is about. */
  hero?: boolean
  id?: string
  children: ReactNode
}

export function Panel({ title, status, tone = 'plain', hero = false, id, children }: Props) {
  const classes = [styles.panel, styles[tone], hero && styles.hero].filter(Boolean).join(' ')
  return (
    <section id={id} aria-label={title} className={classes}>
      {hero && (
        <>
          <span aria-hidden="true" className={`${styles.tick} ${styles.topLeft}`} />
          <span aria-hidden="true" className={`${styles.tick} ${styles.topRight}`} />
          <span aria-hidden="true" className={`${styles.tick} ${styles.bottomLeft}`} />
          <span aria-hidden="true" className={`${styles.tick} ${styles.bottomRight}`} />
        </>
      )}
      {title && (
        <div className={styles.bar}>
          <h2 className="label">{title}</h2>
          {status !== undefined && <span className="label">{status}</span>}
        </div>
      )}
      {children}
    </section>
  )
}

import styles from './Segments.module.css'

interface Props {
  count: number
  lit: number
  tone?: 'mark' | 'warn'
  tall?: boolean
}

/** A row of LED-style segments. Decorative: say the value in text beside it. */
export function Segments({ count, lit, tone = 'mark', tall = false }: Props) {
  const on = `${styles.segment} ${styles[tone]}`
  return (
    <div aria-hidden="true" className={`${styles.row} ${tall ? styles.tall : ''}`}>
      {Array.from({ length: count }, (_, i) => (
        <span key={i} className={i < lit ? on : styles.segment} />
      ))}
    </div>
  )
}

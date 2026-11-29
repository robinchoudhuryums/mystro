import type { ButtonHTMLAttributes } from 'react'
import styles from './Button.module.css'

type Variant = 'primary' | 'outline' | 'quiet'

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  mono?: boolean
}

export function Button({ variant = 'outline', mono = false, className, type, ...rest }: Props) {
  const classes = [styles.button, styles[variant], mono && styles.mono, className]
  return <button type={type ?? 'button'} className={classes.filter(Boolean).join(' ')} {...rest} />
}

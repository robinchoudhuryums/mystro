import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'
import { Button } from './Button'
import { Panel } from './Panel'
import { ScreenHeader } from './ScreenHeader'

interface Props {
  children: ReactNode
}

interface State {
  error: Error | null
}

/**
 * Catches an exception thrown while a screen renders. Without it React unmounts the whole
 * page and leaves it blank; with it the nav stays, the screen says what broke, and going
 * to another section starts clean (the shell keys this on the address).
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('A screen failed to render', error, info.componentStack)
  }

  render(): ReactNode {
    const { error } = this.state
    if (error === null) return this.props.children
    return (
      <>
        <ScreenHeader
          meta={['A bug']}
          title="This screen stopped working."
          lede="Nothing was lost: your files and runs are untouched. This is a fault in the app, not in your audio."
        />
        <Panel tone="empty">
          <p role="alert">{error.message || String(error)}</p>
          <Button variant="primary" onClick={() => window.location.reload()}>
            Reload the app
          </Button>
        </Panel>
      </>
    )
  }
}

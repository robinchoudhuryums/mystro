import { Link } from 'react-router-dom'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'

/** Shown by a screen that needs a run when there is none, or the one asked for is gone. */
export function NoRun({ title, problem }: { title: string; problem?: string | null }) {
  return (
    <>
      <ScreenHeader
        meta={[problem ? 'Not found' : 'Nothing yet']}
        title={title}
        lede={problem ?? 'There is no run to show yet. Master or analyze a bounce first.'}
      />
      <Panel tone="empty">
        <p>
          <Link to="/" style={{ textDecoration: 'underline' }}>
            Go to Master
          </Link>{' '}
          to bring in a bounce.
        </p>
      </Panel>
    </>
  )
}

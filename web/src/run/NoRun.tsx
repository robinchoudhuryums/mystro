import { Link } from 'react-router-dom'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'

interface Props {
  title: string
  /** Why the run asked for could not be opened. */
  problem?: string | null
  /** Why the list of runs could not be read: then "nothing yet" would be untrue. */
  unread?: string | null
}

/** Shown by a screen that needs a run when there is none, or the one asked for is gone. */
export function NoRun({ title, problem, unread }: Props) {
  if (unread) {
    return <ScreenHeader meta={['Not loaded']} title="The runs could not be read." lede={unread} />
  }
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

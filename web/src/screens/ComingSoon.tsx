import type { Section } from '../shell/sections'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'

/** Stands in for a screen the new app does not have yet. */
export function ComingSoon({ section }: { section: Section }) {
  return (
    <>
      <ScreenHeader meta={['Not built yet']} title={`${section.label}.`} lede={section.purpose} />
      <Panel tone="empty" title="Still in the old app">
        <p>
          This screen has not been moved to the new app. Everything it will do works today in the
          old one: run <code>masterbench ui</code>.
        </p>
      </Panel>
    </>
  )
}

import { useEffect, useState } from 'react'
import { api, message } from '../api/client'
import type { AnalysisPage } from '../api/types'
import { MixNotes } from '../analyze/MixNotes'
import { Since } from '../analyze/Since'
import { Spectrum } from '../analyze/Spectrum'
import { Dynamics, LowEnd, Song } from '../analyze/panels'
import { Findings } from '../master/panels'
import { NoRun } from '../run/NoRun'
import { RunPicker } from '../run/RunPicker'
import { useCurrentRun } from '../run/currentRun'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'
import styles from './Compare.module.css'

function against(page: AnalysisPage): string {
  const curve = page.spectrum.curve
  if (curve) return `measured against your ${curve.references} ${page.run.genre ?? ''} references`.replace('  ', ' ')
  if (page.spectrum.levels_db.reference) return 'measured against its reference'
  return 'measured on its own, with no reference to compare'
}

export function Analyze() {
  const { runId, recent, ready, error, choose } = useCurrentRun()
  const [loaded, setLoaded] = useState<{ id: string; page: AnalysisPage | null; error: string | null } | null>(null)

  useEffect(() => {
    if (!runId) return
    let current = true
    api.get<AnalysisPage>(`/api/runs/${runId}/analysis`).then(
      (page) => current && setLoaded({ id: runId, page, error: null }),
      (reason: unknown) => current && setLoaded({ id: runId, page: null, error: message(reason) }),
    )
    return () => {
      current = false
    }
  }, [runId])

  if (ready && !runId) return <NoRun title="Nothing to analyze yet." unread={error} />
  if (loaded?.id === runId && loaded?.error) return <NoRun title="That run is not here." problem={loaded.error} />
  const page = loaded?.id === runId ? loaded.page : null
  if (!page) return <ScreenHeader meta={['Loading']} title="Reading the measurements." lede="Opening the run." />

  const facts = [page.run.title, page.key_by_hand ?? page.key, page.tempo_bpm ? `${Math.round(page.tempo_bpm)} BPM` : null]
  return (
    <>
      <ScreenHeader
        meta={[...facts.filter((fact): fact is string => Boolean(fact)), 'Measurements only']}
        title="What the mix is doing."
        lede={`${page.run.title}, ${against(page)}. These are measurements; nothing here has heard the track.`}
        actions={<RunPicker runId={page.run.id} recent={recent} onChoose={choose} />}
      />
      <div className={styles.columns}>
        <div className={styles.main}>
          <Panel hero title="Tonal balance">
            <Spectrum page={page} />
          </Panel>
          <LowEnd key={page.run.id} page={page} />
          <Since key={page.run.id} runId={page.run.id} />
          <Findings findings={page.findings} limit={40} />
        </div>
        <div className={styles.side}>
          <Song page={page} />
          <Dynamics page={page} />
          <MixNotes key={page.run.id} page={page} />
        </div>
      </div>
    </>
  )
}

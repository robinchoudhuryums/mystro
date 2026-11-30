import type { Finding, ReferenceUsed, RunView } from '../api/types'
import type { Player } from '../player/engine'
import { clock } from '../player/levels'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { Segments } from '../ui/Segments'
import styles from './panels.module.css'
import { ranked } from './words'

const SHOWN = 6
const METER = { low: -24, high: -6, segments: 36 }

interface FindingsProps {
  findings: Finding[]
  /** With a player, findings that point at a moment get a button that jumps there. */
  player?: Player
  /** How many to list before saying how many more there are. */
  limit?: number
}

export function Findings({ findings, player, limit = SHOWN }: FindingsProps) {
  const listed = ranked(findings)
  const count = `${listed.length} ${listed.length === 1 ? 'finding' : 'findings'}`
  return (
    <Panel title="Worth a listen" status={count}>
      {listed.length === 0 && <p className="muted">Nothing was flagged in the mix or the master.</p>}
      <ol className={styles.findings}>
        {listed.slice(0, limit).map((finding, index) => (
          <li key={`${finding.code}-${finding.at_s}-${finding.role}`} className={styles.finding}>
            <span className={`${styles.number} ${styles[finding.severity]}`}>{String(index + 1).padStart(2, '0')}</span>
            <span className={styles.message}>
              {finding.message}
              <span className="label"> {finding.role}</span>
            </span>
            {finding.at_s !== null && !player && <span className="mono small muted">{clock(finding.at_s)}</span>}
            {finding.at_s !== null && player && (
              <Button mono aria-label={`Jump to ${clock(finding.at_s)}`} onClick={() => player.seek(finding.at_s ?? 0)}>
                {clock(finding.at_s)}
              </Button>
            )}
          </li>
        ))}
      </ol>
      {listed.length > limit && <p className="small muted">And {listed.length - limit} more, in Analyze.</p>}
    </Panel>
  )
}

function Stat({ name, value, unit }: { name: string; value: string; unit: string }) {
  return (
    <div className={styles.stat}>
      <div className="label">{name}</div>
      <div className={styles.statValue}>
        {value}
        <span> {unit}</span>
      </div>
    </div>
  )
}

export function LoudnessPanel({ run }: { run: RunView }) {
  const mastered = run.loudness.master
  const shown = mastered ?? run.loudness.mix
  const target = run.target_lufs
  const onTarget = mastered && target !== null && Math.abs(mastered.lufs - target) <= 0.5
  const span = METER.high - METER.low
  const lit = Math.round(((Math.min(METER.high, Math.max(METER.low, shown.lufs)) - METER.low) / span) * METER.segments)
  const status = !mastered ? 'The mix' : onTarget ? 'On target' : target === null ? 'Reference loudness' : 'Off target'
  return (
    <Panel title="Loudness" status={status}>
      <div className={styles.big}>
        {shown.lufs.toFixed(1)}
        <span> LUFS</span>
      </div>
      <div
        role="img"
        aria-label={`Loudness meter from ${METER.low} to ${METER.high} LUFS, lit to ${shown.lufs.toFixed(1)}${target !== null ? `; the target is ${target}` : ''}`}
        className={styles.meter}
      >
        <Segments count={METER.segments} lit={lit} tall />
        <div className={styles.scale}>
          <span>{METER.low}</span>
          <span>{target !== null ? `Target ${target}` : 'No fixed target'}</span>
          <span>{METER.high}</span>
        </div>
      </div>
      <div className={styles.stats}>
        <Stat name="True peak" value={shown.true_peak_dbtp.toFixed(1)} unit="dBTP" />
        <Stat name="Range" value={shown.lra.toFixed(1)} unit="LU" />
        {run.limiter_db !== null ? (
          <Stat name="Limiter" value={run.limiter_db.toFixed(1)} unit="dB" />
        ) : (
          <Stat name="Crest" value={shown.crest_db.toFixed(1)} unit="dB" />
        )}
      </div>
    </Panel>
  )
}

const MATCH_SEGMENTS = 30

function Match({ name, similarity, chosen }: { name: string; similarity: number | null; chosen: boolean }) {
  const lit = similarity === null ? 0 : Math.round(Math.max(0, similarity) * MATCH_SEGMENTS)
  return (
    <div className={chosen ? styles.match : styles.matchOther}>
      <div className={styles.matchRow}>
        <span>{name}</span>
        <span className="mono">{similarity === null ? 'not compared' : similarity.toFixed(2)}</span>
      </div>
      <Segments count={MATCH_SEGMENTS} lit={lit} />
    </div>
  )
}

export function ReferencePanel({ reference, level }: { reference: ReferenceUsed | null; level?: number }) {
  if (reference === null) {
    return (
      <Panel title="Reference" status="None">
        <p className="muted">This run was not compared with a reference track.</p>
      </Panel>
    )
  }
  return (
    <Panel title="Reference" status={reference.picked ? 'Picked automatically' : 'Chosen by you'}>
      {reference.picked ? (
        <>
          <Match name={reference.name} similarity={reference.similarity} chosen />
          {reference.others.map((other) => (
            <Match key={other.name} name={other.name} similarity={other.similarity} chosen={false} />
          ))}
          {reference.why && <p className="small muted">Closest in {reference.why}.</p>}
        </>
      ) : (
        <div className={styles.matchRow}>
          <span className={styles.strong}>{reference.name}</span>
          {level !== undefined && <span className="mono">{level.toFixed(1)} LUFS</span>}
        </div>
      )}
    </Panel>
  )
}

export function FilesPanel({ run }: { run: RunView }) {
  if (run.files.length === 0) return null
  return (
    <Panel title="Files">
      <ul className={styles.files}>
        {run.files.map((file) => (
          <li key={file.name}>
            <span>{file.label}</span>
            <a href={file.url} download className={styles.download}>
              Save a copy
            </a>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { Calibration, CheckState, InstallCheck, Job, SettingsView, System } from '../api/types'
import { ClaudeCode, Files, Mastering, NotesSettings } from '../settings/panels'
import type { PanelProps } from '../settings/panels'
import { useSession } from '../shell/sessionContext'
import { useTheme } from '../theme'
import type { Theme } from '../theme'
import { Button } from '../ui/Button'
import { Panel } from '../ui/Panel'
import { ScreenHeader } from '../ui/ScreenHeader'
import { Segments } from '../ui/Segments'
import styles from './Settings.module.css'

const THEMES: { theme: Theme; label: string }[] = [
  { theme: 'night', label: 'Night' },
  { theme: 'day', label: 'Day' },
]

function Look() {
  const { choice, theme, choose } = useTheme()
  const following = choice === 'system'
  return (
    <Panel title="Look">
      <div role="group" aria-label="Theme" className={styles.swatches}>
        {THEMES.map((option) => (
          <button
            key={option.theme}
            type="button"
            aria-pressed={theme === option.theme}
            disabled={following}
            data-theme={option.theme}
            className={styles.swatch}
            onClick={() => choose(option.theme)}
          >
            <span aria-hidden="true" className={styles.swatchArt}>
              <span />
              <span />
            </span>
            {option.label}
          </button>
        ))}
      </div>
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={following}
          onChange={(event) => choose(event.target.checked ? 'system' : theme)}
        />
        Follow the Mac's appearance
      </label>
    </Panel>
  )
}

function Listening() {
  const { session, markCalibrated, tookBreak } = useSession()
  const [playing, setPlaying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const player = useRef<HTMLAudioElement | null>(null)

  useEffect(() => () => player.current?.pause(), [])

  const toggleNoise = async () => {
    setError(null)
    if (playing) {
      player.current?.pause()
      setPlaying(false)
      return
    }
    try {
      if (player.current === null) {
        const noise = await api.get<Calibration>('/api/session/calibration')
        player.current = new Audio(noise.url)
        player.current.addEventListener('ended', () => setPlaying(false))
      }
      player.current.currentTime = 0
      await player.current.play()
      setPlaying(true)
    } catch (reason) {
      setError(message(reason))
    }
  }

  const act = (action: () => Promise<void>) => {
    setError(null)
    action().catch((reason: unknown) => setError(message(reason)))
  }

  const target = session?.spl_target_db ?? 78
  return (
    <Panel id="listening" title="Listening" tone="intro">
      <p className="small">
        Judging loudness at a different level each day misleads. Play the noise, read a phone SPL
        meter at your seat, and set your monitors until it shows {target} dB.
      </p>
      <div className={styles.actions}>
        <Button variant="primary" onClick={() => void toggleNoise()}>
          {playing ? 'Stop the noise' : 'Play calibration noise'}
        </Button>
        <Button
          aria-pressed={session?.calibrated ?? false}
          disabled={session === null || session.calibrated}
          onClick={() => act(markCalibrated)}
        >
          {session?.calibrated ? 'Calibrated for this session' : 'Mark as calibrated'}
        </Button>
      </div>
      <div className={styles.row}>
        <div>
          <div className={styles.strong}>Breaks</div>
          <div className="small">
            {session === null
              ? 'Reminds you when you have listened for a while.'
              : `A reminder every ${session.break_interval_min} minutes. ${Math.round(session.minutes_since_break)} since the last one.`}
          </div>
        </div>
        <Button disabled={session === null} onClick={() => act(tookBreak)}>
          I took a break
        </Button>
      </div>
      {error && <p role="alert">{error}</p>}
    </Panel>
  )
}

const STATE_WORDS: Record<CheckState, string> = {
  pass: 'Works',
  warning: 'Warning',
  fail: 'Fails',
  skipped: 'Skipped',
}

function CheckResult({ result }: { result: InstallCheck }) {
  return (
    <ul role="list" className={styles.findings} aria-label="What the check found">
      {result.checks.map((row) => (
        <li key={row.name} className={styles.finding} data-state={row.state}>
          <div className={styles.findingHead}>
            <span className={styles.strong}>{row.label}</span>
            <span className={`label ${styles[row.state]}`}>{STATE_WORDS[row.state]}</span>
          </div>
          <p className="small">{row.found}</p>
          {row.fix && <p className="small muted">To do: {row.fix}</p>}
        </li>
      ))}
    </ul>
  )
}

export function Install() {
  const [system, setSystem] = useState<System | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const check = useJob<InstallCheck>()

  useEffect(() => {
    api
      .get<System>('/api/system')
      .then(setSystem)
      .catch((reason: unknown) => setLoadError(message(reason)))
  }, [])

  const job = check.job
  const status = check.busy ? 'Checking' : job?.result ? (job.result.failed ? 'Needs attention' : 'Working') : undefined
  return (
    <Panel title="This install" status={status}>
      {loadError && <p role="alert">{loadError}</p>}
      {system && (
        <dl className={styles.facts}>
          <div className={styles.fact}>
            <dt>Version</dt>
            <dd>{system.version}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Everything is kept in</dt>
            <dd>{system.data_root}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Targets</dt>
            <dd>
              {system.targets.lufs} LUFS, {system.targets.true_peak_dbtp.toFixed(1)} dBTP
            </dd>
          </div>
        </dl>
      )}
      <p className="small muted">
        The check tries each piece this tool leans on with a few seconds of generated audio:
        analysis, the encoders, both tuning engines, Matchering, your plugins. It sends and
        downloads nothing. <code>masterbench doctor</code> in Terminal does the same.
      </p>
      <div className={styles.actions}>
        <Button
          disabled={check.busy}
          onClick={() => check.start(() => api.post<Job<InstallCheck>>('/api/system/check'))}
        >
          {check.busy ? 'Checking' : 'Check this install'}
        </Button>
      </div>
      {check.busy && job && (
        <div className={styles.progress} role="status">
          <Segments count={30} lit={Math.round(job.fraction * 30)} tall />
          <span className="label">{job.stage || 'Waiting'}</span>
        </div>
      )}
      {check.error && <p role="alert">{check.error}</p>}
      {!check.busy && job?.result && <CheckResult result={job.result} />}
    </Panel>
  )
}

function Saved() {
  const [settings, setSettings] = useState<SettingsView | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.get<SettingsView>('/api/settings').then(setSettings, (reason: unknown) => setError(message(reason)))
  }, [])

  const save: PanelProps['save'] = (change) => {
    setError(null)
    setSaid(null)
    api.put<SettingsView>('/api/settings', change).then(
      (next) => {
        setSettings(next)
        setSaid(`Saved to ${next.settings_file}.`)
      },
      (reason: unknown) => setError(message(reason)),
    )
  }

  if (!settings) return error ? <p role="alert">{error}</p> : null
  return (
    <>
      <Mastering settings={settings} save={save} />
      <Files settings={settings} save={save} />
      <NotesSettings settings={settings} save={save} />
      <ClaudeCode settings={settings} save={save} />
      <div aria-live="polite" className={styles.saved}>
        {said && <p className="small muted">{said}</p>}
        {error && <p role="alert">{error}</p>}
      </div>
    </>
  )
}

export function Settings() {
  const { hash } = useLocation()

  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [hash])

  return (
    <>
      <ScreenHeader
        meta={['Local only', 'Audio stays on this Mac']}
        title="Settings."
        lede="Everything runs on this Mac. Audio never leaves it; the two optional Claude features send numbers only."
      />
      <div className={styles.grid}>
        <Look />
        <Listening />
        <Saved />
        <Install />
      </div>
    </>
  )
}

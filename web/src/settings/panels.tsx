import { useState } from 'react'
import type { SettingsView } from '../api/types'
import { Button } from '../ui/Button'
import ui from '../ui/Fields.module.css'
import { Panel } from '../ui/Panel'
import { Segments } from '../ui/Segments'

type Change = Partial<Pick<
  SettingsView,
  | 'target_lufs'
  | 'ceiling_dbtp'
  | 'default_genre'
  | 'default_reference'
  | 'watch_auto_master'
  | 'notes_model'
  | 'notes_monthly_cap_usd'
  | 'mcp_allow_writes'
  | 'break_interval_min'
>>

export interface PanelProps {
  settings: SettingsView
  save: (change: Change) => void
}

interface NumberProps {
  label: string
  hint: string
  value: number
  step: number
  onSave: (value: number) => void
}

/** A number that is saved when the field is left or Enter is pressed, not on every key. */
function NumberField({ label, hint, value, step, onSave }: NumberProps) {
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    if (draft !== null && draft.trim() !== '' && Number(draft) !== value) onSave(Number(draft))
    setDraft(null)
  }
  return (
    <label className={ui.field}>
      <span className="label">{label}</span>
      <input
        type="number"
        step={step}
        value={draft ?? String(value)}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
      />
      <span className="small muted">{hint}</span>
    </label>
  )
}

export function Mastering({ settings, save }: PanelProps) {
  return (
    <Panel id="mastering" title="Mastering">
      <NumberField label="Loudness target, LUFS" hint="Spotify plays everything at -14." value={settings.target_lufs} step={0.5} onSave={(value) => save({ target_lufs: value })} />
      <NumberField label="True-peak ceiling, dBTP" hint="Room for lossy encoding; -1 is the usual ask." value={settings.ceiling_dbtp} step={0.1} onSave={(value) => save({ ceiling_dbtp: value })} />
      <label className={ui.field}>
        <span className="label">Genre to start on</span>
        <select value={settings.default_genre} onChange={(event) => save({ default_genre: event.target.value })}>
          {settings.genres.map((genre) => (
            <option key={genre}>{genre}</option>
          ))}
        </select>
      </label>
      <fieldset style={{ margin: 0, padding: 0, border: 0 }}>
        <legend className="label" style={{ paddingBottom: 8 }}>
          When no reference is named
        </legend>
        <label className={ui.check}>
          <input type="radio" name="reference" checked={settings.default_reference === 'default'} onChange={() => save({ default_reference: 'default' })} />
          Use the genre's default
        </label>
        <label className={ui.check}>
          <input type="radio" name="reference" checked={settings.default_reference === 'auto'} onChange={() => save({ default_reference: 'auto' })} />
          Pick the closest one in the genre
        </label>
      </fieldset>
    </Panel>
  )
}

export function Files({ settings, save }: PanelProps) {
  return (
    <Panel title="Files">
      <dl className={ui.rows}>
        <div>
          <dt>Everything is kept in</dt>
          <dd>{settings.data_root}</dd>
        </div>
        <div>
          <dt>Watch folder</dt>
          <dd>{settings.inbox}</dd>
        </div>
        <div>
          <dt>Index{settings.synced ? ', kept off the synced folder' : ''}</dt>
          <dd>{settings.index}</dd>
        </div>
      </dl>
      <label className={ui.check}>
        <input type="checkbox" checked={settings.watch_auto_master} onChange={(event) => save({ watch_auto_master: event.target.checked })} />
        <span>
          <span className={ui.strong}>Master bounces dropped in the watch folder</span>
          <span className="small muted" style={{ display: 'block' }}>
            Off: they are only analyzed, and you choose when to master. The subfolder sets the genre. Restart{' '}
            <code>masterbench watch</code> after changing this.
          </span>
        </span>
      </label>
    </Panel>
  )
}

export function NotesSettings({ settings, save }: PanelProps) {
  const share = settings.notes_monthly_cap_usd > 0 ? Math.min(1, settings.notes_spent_usd / settings.notes_monthly_cap_usd) : 1
  return (
    <Panel title="Mix notes from Claude">
      <dl className={ui.rows}>
        <div>
          <dt>API key</dt>
          <dd>{settings.notes_key}</dd>
        </div>
        <div>
          <dt>Spent this month</dt>
          <dd>
            ${settings.notes_spent_usd.toFixed(2)} of ${settings.notes_monthly_cap_usd.toFixed(2)}
          </dd>
        </div>
      </dl>
      <Segments count={40} lit={Math.round(share * 40)} tone={share >= 1 ? 'warn' : 'mark'} />
      <label className={ui.field}>
        <span className="label">Model</span>
        <select value={settings.notes_model} onChange={(event) => save({ notes_model: event.target.value })}>
          {settings.notes_models.map((model) => (
            <option key={model}>{model}</option>
          ))}
        </select>
      </label>
      <NumberField label="Monthly cap, US dollars" hint="Nothing is sent once a request would pass this, unless you say so." value={settings.notes_monthly_cap_usd} step={1} onSave={(value) => save({ notes_monthly_cap_usd: value })} />
      <p className="small muted">Notes are optional and never sent without you asking. You see what would be sent, and its cost, first.</p>
    </Panel>
  )
}

export function ClaudeCode({ settings, save }: PanelProps) {
  const [copied, setCopied] = useState(false)
  const copy = () => {
    void navigator.clipboard?.writeText(settings.mcp_command).then(() => setCopied(true))
  }
  return (
    <Panel title="Claude Code and the Claude app">
      <label className={ui.check}>
        <input type="checkbox" checked={!settings.mcp_allow_writes} onChange={(event) => save({ mcp_allow_writes: !event.target.checked })} />
        <span>
          <span className={ui.strong}>Read-only</span>
          <span className="small muted" style={{ display: 'block' }}>
            It can look at your runs but not master anything. Restart the connection after changing this.
          </span>
        </span>
      </label>
      <pre tabIndex={0} style={{ margin: 0, padding: 12, border: '1px solid var(--line)', fontFamily: 'var(--mono)', fontSize: 13, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
        {settings.mcp_command}
      </pre>
      <div className={ui.actions}>
        <Button onClick={copy}>Copy the command</Button>
        {copied && <span role="status" className="small">Copied.</span>}
      </div>
      <p className="small muted">Run it in Terminal from the repository to let Claude Code query your runs.</p>
    </Panel>
  )
}

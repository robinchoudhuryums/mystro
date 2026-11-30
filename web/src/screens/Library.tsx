import { useCallback, useEffect, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, message } from '../api/client'
import { useJob } from '../api/jobs'
import type { Job, LibraryPage, LibraryReference } from '../api/types'
import { Button } from '../ui/Button'
import ui from '../ui/Fields.module.css'
import { Panel } from '../ui/Panel'
import { Progress } from '../ui/Progress'
import { ScreenHeader } from '../ui/ScreenHeader'
import layout from './Compare.module.css'
import styles from './Library.module.css'

const NEW_GENRE = '+new'

interface ReferencesProps {
  page: LibraryPage
  genre: string
  onGenre: (genre: string) => void
  onChanged: () => void
}

function References({ page, genre, onGenre, onChanged }: ReferencesProps) {
  const id = useId()
  const add = useJob<LibraryReference>()
  const curve = useJob<{ references: number }>()
  const [file, setFile] = useState<File | null>(null)
  const [notes, setNotes] = useState('')
  const [fresh, setFresh] = useState('')
  const [removing, setRemoving] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const adding = genre === NEW_GENRE
  const current = page.genres.find((option) => option.name === genre)
  const target = adding ? fresh.trim().toLowerCase() : genre
  const added = add.job?.result?.spec
  const built = curve.job?.result

  useEffect(() => {
    if (added) onChanged()
  }, [added, onChanged])
  useEffect(() => {
    if (built) onChanged()
  }, [built, onChanged])

  const act = (request: Promise<unknown>) => {
    setError(null)
    request.then(onChanged).catch((reason: unknown) => setError(message(reason)))
  }
  const start = () => {
    const form = new FormData()
    if (file) form.set('file', file)
    form.set('genre', target)
    form.set('notes', notes)
    add.start(() => api.post<Job<LibraryReference>>('/api/library/references', form))
    if (adding) onGenre(target)
  }
  const usable = current?.references.filter((ref) => ref.usable_for_curves).length ?? 0

  return (
    <>
      <Panel hero title="References" status={current ? `${current.references.length} in ${genre}` : undefined}>
        <div className={ui.actions}>
          <div role="group" aria-label="Genre" className={styles.genres}>
            {page.genres.map((option) => (
              <button key={option.name} type="button" aria-pressed={option.name === genre} onClick={() => onGenre(option.name)}>
                {option.name}
              </button>
            ))}
            <button type="button" aria-pressed={adding} onClick={() => onGenre(NEW_GENRE)}>
              New genre
            </button>
          </div>
          <Link to="/settings#mastering" className={ui.link}>
            {page.pick_closest ? 'The closest one is picked for each mix' : "The genre's default is used unless you choose"}
          </Link>
        </div>
        <ul className={styles.references}>
          {current?.references.map((ref) => (
            <li key={ref.spec} className={ref.quality === 'poor' ? styles.poor : undefined}>
              <div className={styles.name}>
                <div className={ui.strong}>{ref.name}</div>
                <div className="mono small muted">
                  {ref.lufs.toFixed(1)} LUFS{ref.tempo_bpm ? `, ${ref.tempo_bpm} BPM` : ''}
                  {ref.key ? `, ${ref.key}` : ''}
                </div>
                {ref.issues.map((issue) => (
                  <div key={issue} className="small">
                    {issue}
                  </div>
                ))}
              </div>
              {ref.quality && <span className={styles.badge}>{ref.quality}</span>}
              {ref.is_default ? (
                <span className={styles.default}>Genre default</span>
              ) : (
                <Button onClick={() => act(api.put(`/api/library/references/${ref.genre}/${encodeURIComponent(ref.name)}/default`, {}))}>Make default</Button>
              )}
              {removing === ref.spec ? (
                <Button
                  aria-label={`Really remove ${ref.name}`}
                  onClick={() => {
                    setRemoving(null)
                    act(api.delete(`/api/library/references/${ref.genre}/${encodeURIComponent(ref.name)}`))
                  }}
                >
                  Really remove
                </Button>
              ) : (
                <Button aria-label={`Remove ${ref.name}`} onClick={() => setRemoving(ref.spec)}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
        {current && current.references.length === 0 && <p className="muted">No references in {genre} yet.</p>}
        <div className={styles.add}>
          {adding && (
            <label className={ui.field}>
              <span className="label">Name of the new genre</span>
              <input type="text" value={fresh} placeholder="boom-bap" onChange={(event) => setFresh(event.target.value)} />
            </label>
          )}
          <label htmlFor={`${id}-file`} className={ui.field}>
            <span className="label">A reference track to add{target ? ` to ${target}` : ''}</span>
            <input id={`${id}-file`} type="file" accept=".wav,.aif,.aiff,.flac,.mp3,.m4a,.aac,.ogg,.opus" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
          <label className={ui.field}>
            <span className="label">Why this one (optional)</span>
            <input type="text" value={notes} onChange={(event) => setNotes(event.target.value)} />
          </label>
          <div>
            <Button variant="primary" disabled={add.busy || !file || !target} onClick={start}>
              Add it
            </Button>
          </div>
          <p className="small muted">A lossless file is best. Lossy rips, clipped or mono tracks are flagged and left out of curves and automatic picks.</p>
        </div>
        {add.busy && <Progress job={add.job} />}
        {(error ?? add.error) && <p role="alert">{error ?? add.error}</p>}
      </Panel>
      {current && (
        <Panel title={`The ${genre} curve`} tone="verse" status={current.curve ? `From ${current.curve.references} references` : 'Not built'}>
          <p className="small">
            {current.curve
              ? `Built from ${current.curve.references} references. With few, the range is narrow and small differences fall outside it; five or more make it a fair yardstick.`
              : 'A target curve is the range your references cover at each frequency. Once built, it judges tonal balance for every run in this genre, and a bounce can be mastered toward it.'}
          </p>
          <div>
            <Button disabled={curve.busy || usable < 1} onClick={() => curve.start(() => api.post<Job<{ references: number }>>(`/api/library/curves/${genre}`))}>
              {current.curve ? 'Rebuild the curve' : 'Build the curve'}
            </Button>
          </div>
          {curve.busy && <Progress job={curve.job} />}
          {curve.error && <p role="alert">{curve.error}</p>}
        </Panel>
      )}
    </>
  )
}

function Chains({ page, onChanged }: { page: LibraryPage; onChanged: () => void }) {
  const [name, setName] = useState<string | null>(null)
  const [toml, setToml] = useState('')
  const [saveAs, setSaveAs] = useState('')
  const [plugins, setPlugins] = useState<{ path: string; format: string; names: string[] }[] | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const fail = (reason: unknown) => setError(message(reason))
  const open = (chain: string) => {
    setError(null)
    setSaid(null)
    api.get<{ toml: string }>(`/api/library/chains/${chain}`).then((found) => {
      setName(chain)
      setSaveAs(chain)
      setToml(found.toml)
    }, fail)
  }
  const save = () => {
    setError(null)
    api.put<{ name: string }>(`/api/library/chains/${encodeURIComponent(saveAs.trim())}`, { toml }).then((saved) => {
      setSaid(`Saved as ${saved.name}.`)
      setName(saved.name)
      onChanged()
    }, fail)
  }
  const capture = (path: string, pluginName?: string) => {
    setError(null)
    api.post<{ toml: string }>('/api/library/plugins/capture', { toml, path, plugin_name: pluginName ?? null }).then((found) => {
      setToml(found.toml)
      setSaid('Added with its current settings. Save the chain to keep it.')
    }, fail)
  }

  return (
    <Panel title="Mastering chains" status={`${page.chains.length}`}>
      <ul className={styles.chains}>
        {page.chains.map((chain) => (
          <li key={chain.name}>
            <button type="button" aria-pressed={chain.name === name} onClick={() => open(chain.name)}>
              <span className={ui.strong}>{chain.name}</span>
              <span className="small muted">{chain.summary}</span>
            </button>
          </li>
        ))}
      </ul>
      {name !== null && (
        <>
          <label className={ui.field}>
            <span className="label">The chain, as TOML</span>
            <textarea rows={10} spellCheck={false} value={toml} onChange={(event) => setToml(event.target.value)} />
          </label>
          <label className={ui.field}>
            <span className="label">Save as</span>
            <input type="text" value={saveAs} onChange={(event) => setSaveAs(event.target.value)} />
          </label>
          <div className={ui.actions}>
            <Button variant="primary" disabled={!saveAs.trim()} onClick={save}>
              Save the chain
            </Button>
            <Button onClick={() => api.get<{ path: string; format: string; names: string[] }[]>('/api/library/plugins').then(setPlugins, fail)}>Find my plugins</Button>
          </div>
          <p className="small muted">Saving under a new name makes a copy. A chain that would not load is refused, with the reason.</p>
        </>
      )}
      {plugins && (
        <ul className={ui.rows}>
          {plugins.length === 0 && <li className="muted">No VST3 or Audio Unit plugins were found in the usual folders.</li>}
          {plugins.map((plugin) => (
            <li key={plugin.path}>
              <span>
                <span className={ui.strong}>{plugin.names.length === 1 ? plugin.names[0] : plugin.path.split('/').pop()}</span> <span className="mono small muted">{plugin.format}</span>
              </span>
              {plugin.names.length > 1 ? (
                <span className={ui.actions}>
                  {plugin.names.map((inner) => (
                    <Button key={inner} aria-label={`Add ${inner} to this chain`} onClick={() => capture(plugin.path, inner)}>
                      Add {inner}
                    </Button>
                  ))}
                </span>
              ) : (
                <Button onClick={() => capture(plugin.path)}>Add to this chain</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {said && <p role="status" className="small">{said}</p>}
      {error && <p role="alert">{error}</p>}
    </Panel>
  )
}

export function Library() {
  const [page, setPage] = useState<LibraryPage | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [genre, setGenre] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    api.get<LibraryPage>('/api/library').then(setPage, (reason: unknown) => setError(message(reason)))
  }, [version])
  const refresh = useCallback(() => setVersion((count) => count + 1), [])

  if (error) return <ScreenHeader meta={['Not available']} title="What your masters are measured against." lede={error} />
  if (!page) return <ScreenHeader meta={['Loading']} title="What your masters are measured against." lede="Reading the library." />

  const withRefs = page.genres.find((option) => option.references.length > 0)?.name
  const shown = genre ?? withRefs ?? page.genres[0]?.name ?? NEW_GENRE
  const total = page.genres.reduce((sum, option) => sum + option.references.length, 0)
  return (
    <>
      <ScreenHeader
        meta={[`${page.genres.length} genres`, `${total} references`, `${page.chains.length} mastering chains`]}
        title="What your masters are measured against."
        lede="Reference tracks by genre, the curves built from them, and the chains you can run before or after matching."
      />
      <div className={layout.columns}>
        <div className={layout.main}>
          <References page={page} genre={shown} onGenre={setGenre} onChanged={refresh} />
        </div>
        <div className={layout.side}>
          <Chains page={page} onChanged={refresh} />
          <Panel title="Vocal chains and tuning styles">
            <ul className={styles.chips}>
              {[...page.vocal_chains, ...page.tuning_styles].map((name) => (
                <li key={name}>{name}</li>
              ))}
            </ul>
            <div>
              <Link to="/vocal" className={ui.link}>
                Open Vocal
              </Link>
            </div>
          </Panel>
          <Panel title="Speakers to check on">
            <ul className={ui.rows}>
              {page.speakers.map((speaker) => (
                <li key={speaker.name}>
                  <span className={ui.strong}>{speaker.label}</span>
                  <span className="small muted">{speaker.description}</span>
                </li>
              ))}
            </ul>
            <p className="small muted">{page.speaker_notice}</p>
          </Panel>
        </div>
      </div>
    </>
  )
}

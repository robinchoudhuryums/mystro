import { useEffect, useState, useSyncExternalStore } from 'react'
import { Player } from './engine'
import type { PlayerState, Source } from './engine'

const TYPING = new Set(['INPUT', 'TEXTAREA', 'SELECT'])
const CONTROLS = new Set(['BUTTON', 'A', 'SUMMARY', ...TYPING])

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable) return true
  if (!TYPING.has(target.tagName)) return false
  const type = target.getAttribute('type') ?? ''
  return !['checkbox', 'radio', 'range', 'button'].includes(type)
}

/**
 * One player for a set of sources, reloaded when the set changes. While it is mounted,
 * space plays or pauses and the digit keys switch version, unless the user is typing.
 */
export function usePlayer(sources: Source[], selected?: string): { player: Player; state: PlayerState } {
  const [player] = useState(() => new Player())
  const state = useSyncExternalStore(player.subscribe, player.getState)
  const key = JSON.stringify(sources.map((source) => [source.id, source.url, source.lufs]))

  useEffect(() => {
    void player.load(sources, selected)
    // `key` stands for the sources: a new array with the same files must not reload them.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [player, key])

  useEffect(() => {
    // A handle for the browser checks in scripts/, as the old player had.
    const host = window as unknown as { masterbenchPlayer?: Player }
    host.masterbenchPlayer = player
    return () => {
      if (host.masterbenchPlayer === player) delete host.masterbenchPlayer
      player.dispose()
    }
  }, [player])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target)) return
      const onControl = event.target instanceof HTMLElement && CONTROLS.has(event.target.tagName)
      if (event.code === 'Space' && !onControl) {
        event.preventDefault()
        player.toggle()
      } else if (/^[1-9]$/.test(event.key)) {
        const index = player.order()[Number(event.key) - 1]
        if (index !== undefined) {
          event.preventDefault()
          player.select(index)
        }
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [player])

  return { player, state }
}

/** The playhead, refreshed every frame while playing. */
export function usePosition(player: Player, state: PlayerState): number {
  const [position, setPosition] = useState(0)

  useEffect(() => {
    let frame = 0
    const tick = () => {
      player.settle()
      setPosition(player.position())
      if (player.getState().playing) frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [player, state])

  return position
}

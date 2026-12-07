import type { Finding, RunView } from '../api/types'

const SEVERITY = { problem: 0, warn: 1, info: 2 }

/** The findings most worth acting on first: problems, then warnings, then notes. */
export function ranked(findings: Finding[]): Finding[] {
  return [...findings].sort((a, b) => SEVERITY[a.severity] - SEVERITY[b.severity])
}

const NUMBER_WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine']

export function ago(stamp: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(stamp).getTime()) / 60000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`
  return new Date(stamp).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/** A day and a time, for naming one run among several. */
export function when(stamp: string): string {
  return new Date(stamp).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

/** The sentence under the title: what was done, against what, and what is left to hear. */
export function lede(run: RunView): string {
  const worth = run.findings.filter((finding) => finding.severity !== 'info').length
  const count = NUMBER_WORDS[worth] ?? String(worth)
  const listen =
    worth === 0
      ? 'Nothing was flagged.'
      : `${count} ${worth === 1 ? 'thing is' : 'things are'} worth a listen${run.kind === 'master' ? ' before you release it' : ''}.`
  if (run.kind !== 'master' || !run.loudness.master) {
    return `Measured at ${run.loudness.mix.lufs.toFixed(1)} LUFS and not mastered yet. ${listen}`
  }
  const against = run.reference
    ? ` against ${run.reference.name}${run.reference.picked && run.genre ? `, the closest match in your ${run.genre} bank` : ''}`
    : run.genre
      ? ` toward your ${run.genre} curve`
      : ''
  return `Mastered to ${run.loudness.master.lufs.toFixed(1)} LUFS${against}. ${listen}`
}

export function meta(run: RunView): string[] {
  const facts = [run.genre, run.key, run.tempo_bpm ? `${Math.round(run.tempo_bpm)} BPM` : null]
  const done = `${run.kind === 'master' ? 'Mastered' : 'Analyzed'} ${ago(run.created_at)}`
  return [...facts.filter((fact): fact is string => Boolean(fact)), done]
}

import { expect, test } from 'vitest'
import type { Finding, RunView } from '../api/types'
import { lede, ranked } from '../master/words'

const finding = (severity: Finding['severity'], code: string): Finding => ({
  code,
  severity,
  message: code,
  at_s: null,
  role: 'mix',
})

const run = (changes: Partial<RunView> = {}): RunView => ({
  id: 'r1',
  track: 'night-drive',
  title: 'Night Drive',
  genre: 'hip-hop',
  kind: 'master',
  created_at: '2026-01-01T00:00:00.000Z',
  duration_s: 68,
  key: 'F minor',
  tempo_bpm: 140,
  target_lufs: -14,
  ceiling_dbtp: -1,
  loudness: {
    mix: { lufs: -18.2, true_peak_dbtp: -3, lra: 6, crest_db: 12 },
    master: { lufs: -14.04, true_peak_dbtp: -1, lra: 5.2, crest_db: 9 },
  },
  limiter_db: 2.1,
  reference: { spec: 'hip-hop/trap ref', name: 'trap ref', picked: true, why: 'tempo', similarity: 0.97, others: [] },
  sources: [],
  unavailable: [],
  selected: 'master',
  sections: [],
  findings: [finding('info', 'a'), finding('warn', 'b'), finding('problem', 'c'), finding('warn', 'd')],
  files: [],
  ...changes,
})

test('findings are listed worst first, keeping their order within a severity', () => {
  expect(ranked(run().findings).map((item) => item.code)).toEqual(['c', 'b', 'd', 'a'])
})

test('the lede says what was done, against what, and what is left to hear', () => {
  expect(lede(run())).toBe(
    'Mastered to -14.0 LUFS against trap ref, the closest match in your hip-hop bank. Three things are worth a listen before you release it.',
  )
  const chosen = run({ reference: { ...run().reference!, picked: false }, findings: [finding('warn', 'b')] })
  expect(lede(chosen)).toBe('Mastered to -14.0 LUFS against trap ref. One thing is worth a listen before you release it.')
  expect(lede(run({ reference: null, findings: [] }))).toBe('Mastered to -14.0 LUFS toward your hip-hop curve. Nothing was flagged.')
  const measured = run({ kind: 'analysis_only', loudness: { mix: run().loudness.mix }, findings: [finding('problem', 'c')] })
  expect(lede(measured)).toBe('Measured at -18.2 LUFS and not mastered yet. One thing is worth a listen.')
})

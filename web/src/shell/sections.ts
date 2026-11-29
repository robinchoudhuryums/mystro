export interface Section {
  path: string
  label: string
  /** What the screen is for, shown until it is built. */
  purpose: string
  built: boolean
}

export const sections: Section[] = [
  { path: '/', label: 'Master', purpose: 'Master a bounce and hear it against the mix and a reference.', built: false },
  { path: '/compare', label: 'Compare', purpose: 'Every version of a track on one clock at one loudness, with blind tests.', built: false },
  { path: '/analyze', label: 'Analyze', purpose: 'Tonal balance, sections, low end and mix notes for a track.', built: false },
  { path: '/stems', label: 'Stems', purpose: 'Rebalance stems from Logic or from a separated bounce.', built: false },
  { path: '/vocal', label: 'Vocal', purpose: 'Check and tune a vocal, and mix it into a beat.', built: false },
  { path: '/batch', label: 'Batch', purpose: 'Master a set of tracks so they sit together.', built: false },
  { path: '/release', label: 'Release', purpose: 'The last checks and the files to upload.', built: false },
  { path: '/progress', label: 'Progress', purpose: 'Habits across your tracks and your blind-test history.', built: false },
  { path: '/library', label: 'Library', purpose: 'References, target curves and chains.', built: false },
  { path: '/settings', label: 'Settings', purpose: 'How MasterBench looks and runs on this Mac.', built: true },
]

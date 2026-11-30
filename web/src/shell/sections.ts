export interface Section {
  path: string
  label: string
}

export const sections: Section[] = [
  { path: '/', label: 'Master' },
  { path: '/compare', label: 'Compare' },
  { path: '/analyze', label: 'Analyze' },
  { path: '/stems', label: 'Stems' },
  { path: '/vocal', label: 'Vocal' },
  { path: '/batch', label: 'Batch' },
  { path: '/release', label: 'Release' },
  { path: '/progress', label: 'Progress' },
  { path: '/library', label: 'Library' },
  { path: '/settings', label: 'Settings' },
]

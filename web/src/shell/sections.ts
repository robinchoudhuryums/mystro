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

/** The section an address belongs to. One the app does not know shows Master, as the routes do. */
export function sectionAt(pathname: string): Section {
  const inside = (section: Section) => pathname === section.path || pathname.startsWith(`${section.path}/`)
  return sections.find((section) => section.path !== '/' && inside(section)) ?? sections[0]
}

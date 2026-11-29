import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { ComingSoon } from './screens/ComingSoon'
import { Master } from './screens/Master'
import { Settings } from './screens/Settings'
import { Shell } from './shell/Shell'
import { sections } from './shell/sections'

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          {sections
            .filter((section) => !section.built)
            .map((section) => (
              <Route key={section.path} path={section.path} element={<ComingSoon section={section} />} />
            ))}
          <Route path="/" element={<Master />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Master />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

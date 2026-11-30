import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Analyze } from './screens/Analyze'
import { ComingSoon } from './screens/ComingSoon'
import { Compare } from './screens/Compare'
import { Master } from './screens/Master'
import { Settings } from './screens/Settings'
import { Stems } from './screens/Stems'
import { Vocal } from './screens/Vocal'
import { VocalMix } from './screens/VocalMix'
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
          <Route path="/compare" element={<Compare />} />
          <Route path="/analyze" element={<Analyze />} />
          <Route path="/stems" element={<Stems />} />
          <Route path="/vocal" element={<Vocal />} />
          <Route path="/vocal/mix" element={<VocalMix />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Master />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

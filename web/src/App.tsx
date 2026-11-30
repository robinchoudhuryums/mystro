import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Analyze } from './screens/Analyze'
import { Batch } from './screens/Batch'
import { Compare } from './screens/Compare'
import { Library } from './screens/Library'
import { Master } from './screens/Master'
import { Progress } from './screens/Progress'
import { Release } from './screens/Release'
import { Settings } from './screens/Settings'
import { Stems } from './screens/Stems'
import { Vocal } from './screens/Vocal'
import { VocalMix } from './screens/VocalMix'
import { Shell } from './shell/Shell'

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/" element={<Master />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/analyze" element={<Analyze />} />
          <Route path="/stems" element={<Stems />} />
          <Route path="/vocal" element={<Vocal />} />
          <Route path="/vocal/mix" element={<VocalMix />} />
          <Route path="/batch" element={<Batch />} />
          <Route path="/release" element={<Release />} />
          <Route path="/progress" element={<Progress />} />
          <Route path="/library" element={<Library />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Master />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

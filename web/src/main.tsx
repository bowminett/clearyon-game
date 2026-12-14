import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Pixel fonts, bundled with the app (SIL Open Font License), so no third-party requests.
import '@fontsource/press-start-2p'
import '@fontsource/vt323'
import './index.css'
import Root from './Root.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)

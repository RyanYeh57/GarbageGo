import '@fontsource-variable/noto-sans-tc/index.css'
import '@fontsource-variable/space-grotesk/index.css'
import '@fontsource/barlow-condensed/600.css'
import './ui/app.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { App } from './App'
import { AppContext, createContainer } from './appContext'
import { StageProvider } from './ui/stage'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppContext value={createContainer()}>
      <BrowserRouter>
        <StageProvider>
          <App />
        </StageProvider>
      </BrowserRouter>
    </AppContext>
  </StrictMode>,
)

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Confirmaciones } from './components/Confirmaciones'
import { iniciarPwa } from './lib/pwa'
import { precargarAlArrancar } from './shell/precargas'
import { ProveedorUI } from './ui'

// Installable app: service worker (production builds) and the install prompt.
iniciarPwa()

// The chunks the first screen will need (a deep-linked panel, a reopened conversation), right away.
precargarAlArrancar()

const raiz = document.getElementById('root')
if (!raiz) throw new Error('index.html has no #root element')

createRoot(raiz).render(
  <StrictMode>
    <ProveedorUI>
      <ErrorBoundary>
        <App />
        {/* The «Deshacer» region and the sheet of what leaves the app (components/useConfirmar.tsx). */}
        <Confirmaciones />
      </ErrorBoundary>
    </ProveedorUI>
  </StrictMode>,
)

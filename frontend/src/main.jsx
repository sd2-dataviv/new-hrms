import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'react-hot-toast'
import App from './App'
import { I18nProvider } from './i18n'
import '@fontsource-variable/inter'
import './index.css'
import { ssoReady } from './services/platformSso'
import ErrorBoundary from './components/ErrorBoundary'
import { installDownloads, isNative, moveRefresh } from './native'

// Installed app (PWA): a new deployment's service worker takes over in the
// background (skipWaiting + clientsClaim). Reload once when it does, so the
// open page switches to the new version instead of running the cached one
// until the next restart. Not on a first visit (no previous worker).
if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
  let reloaded = false
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (reloaded) return
    reloaded = true
    window.location.reload()
  })
}

const queryClient = new QueryClient({
  defaultOptions: {
    // networkMode 'always': offline, a request still runs and fails at once with "You're
    // offline" (the default pauses it, so a Save button would spin with no word)
    // retry 0: api.js already retries what is safe (network, 502-504) twice; a second layer
    // here made 12 requests and a 20 s wait before the error showed
    queries: { retry: 0, staleTime: 30_000, networkMode: 'always' },
    mutations: { networkMode: 'always' },
  },
})

// Awaited, not fire-and-forget: AuthContext seeds its user state from
// localStorage in a useState initialiser that runs once at mount, so a session
// written after the first render would leave the app showing "signed out"
// until a manual reload. Resolves either way — if there is no platform token,
// or the handshake is refused, the normal login form renders as before.
// 34 E2: inside the phone app, files go to the share sheet and the session key to the secure store
const nativeReady = isNative() ? (installDownloads(), moveRefresh()) : Promise.resolve()

Promise.all([ssoReady, nativeReady]).then(() => {
  ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          {/* Phase 7 C: English / Hindi / Arabic (right to left) on the workers' screens */}
          <I18nProvider>
            <ErrorBoundary><App /></ErrorBoundary>
            <Toaster position="bottom-center" containerStyle={{ bottom: 88 }} toastOptions={{ duration: 3000 }} />   {/* not over page headers; above the phone tab bar */}
          </I18nProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </React.StrictMode>
  )
})

import { useEffect, useState } from 'react'
import { AppProvider, useApp } from './state/AppState'
import { AppHeader } from './components/AppHeader'
import { HelpOverlay } from './components/HelpOverlay'
import { ErrorBoundary } from './components/ErrorBoundary'
import { StoryMode } from './story/StoryMode'
import { ExplorerMode } from './explorer/ExplorerMode'
import { TrustPanel } from './trust/TrustPanel'
import { Roadmap } from './roadmap/Roadmap'
import { JudgeMode } from './judge/JudgeMode'
import { MisconceptionBar } from './components/MisconceptionBar'

export function App() {
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  )
}

function Shell() {
  const app = useApp()
  const [help, setHelp] = useState(false)

  /* presenter keys. Documented in the help overlay and in DEMO_SCRIPT.md. */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null
      const typing = el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)
      if (typing) return

      if (e.key === '?' || (e.key === '/' && e.shiftKey)) { e.preventDefault(); setHelp((v) => !v) }
      else if (e.key === 'Escape') { setHelp(false); if (app.judge) app.setJudge(false) }
      else if (e.key === 'j' || e.key === 'J') { e.preventDefault(); app.setJudge(!app.judge) }
      else if (e.key === 'c' || e.key === 'C') { e.preventDefault(); app.setCaptions(!app.captions) }
      else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault()
        if (document.fullscreenElement) void document.exitFullscreen()
        else void document.documentElement.requestFullscreen?.()
      } else if (e.key === 'r' || e.key === 'R') {
        e.preventDefault(); app.setDateIndex(0)
      } else if (e.key === '1') { app.setView('story') }
      else if (e.key === '2') { app.setView('explorer') }
      else if (e.key === '3') { app.setView('trust') }
      else if (e.key === '4') { app.setView('roadmap') }
      else if (e.key === 'ArrowRight' && !e.shiftKey) {
        e.preventDefault(); app.step(1)
      } else if (e.key === 'ArrowLeft' && !e.shiftKey) {
        e.preventDefault(); app.step(-1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [app])

  if (app.booting) return <BootScreen />
  if (app.fatal) return <FatalScreen message={app.fatal} />

  return (
    /* data-app-ready and data-view are the two hooks the Playwright suite waits
       on and asserts against; they are inert in the UI. */
    <div
      className="min-h-screen"
      data-app-ready="true"
      data-view={app.view}
      data-motion={app.reduced ? 'reduced' : 'full'}
    >
      <a href="#main" className="skip-link">Skip to content</a>
      <AppHeader onHelp={() => setHelp(true)} />
      <MisconceptionBar />
      <main id="main" className="pb-24">
        {app.view === 'story' && (
          <ErrorBoundary label="Story mode"><StoryMode /></ErrorBoundary>
        )}
        {app.view === 'explorer' && (
          <ErrorBoundary label="Explorer"><ExplorerMode /></ErrorBoundary>
        )}
        {app.view === 'trust' && (
          <ErrorBoundary label="Trust panel"><TrustPanel /></ErrorBoundary>
        )}
        {app.view === 'roadmap' && (
          <ErrorBoundary label="Roadmap"><Roadmap /></ErrorBoundary>
        )}
      </main>
      {app.judge && <JudgeMode />}
      {help && <HelpOverlay onClose={() => setHelp(false)} />}
      <FootNote />
    </div>
  )
}

function BootScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center p-8">
      <div className="panel w-full max-w-md p-6">
        <div className="label-instrument">LakeWatch</div>
        <h1 className="mt-2 text-xl text-ink-050">Reading local data files</h1>
        <p className="mt-3 text-sm leading-relaxed text-ink-200">
          Every number and image in this demonstration is read from files on this machine.
          Nothing is fetched from the network.
        </p>
        <div className="mt-5 flex items-center gap-3">
          <span className="h-2 w-2 animate-pulse rounded-full bg-water-300" />
          <span className="label-instrument">validating schemas&hellip;</span>
        </div>
      </div>
    </div>
  )
}

function FatalScreen({ message }: { message: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-8">
      <div className="panel border-drift-400/40 p-6" role="alert">
        <div className="label-instrument text-drift-300">Startup failed</div>
        <h1 className="mt-2 text-xl text-ink-050">The demo could not read its data</h1>
        <p className="mt-3 text-sm text-ink-100">{message}</p>
        <ol className="mt-4 space-y-2 text-sm text-ink-200">
          <li>1. Generate the exports: <code className="value-data text-water-200">npm run data:export</code></li>
          <li>2. Serve the folder: <code className="value-data text-water-200">npm run preview</code></li>
        </ol>
      </div>
    </div>
  )
}

function FootNote() {
  return (
    <footer className="border-t border-white/8 px-6 py-6">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-2 text-xs text-ink-300 sm:flex-row sm:items-center sm:justify-between">
        <span>
          Contains modified Copernicus Sentinel data 2017&ndash;2026. Embeddings by IBM-ESA
          TerraMind 1.0 Base. Lake outlines &copy; OpenStreetMap contributors (ODbL). Permanent
          water &copy; JRC Global Surface Water (CC BY 4.0).
        </span>
        <span className="label-instrument">
          Explanation and demonstration only &middot; no ground truth exists &middot; accuracy unknown
        </span>
      </div>
    </footer>
  )
}

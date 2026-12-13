import { Menu, Search } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api'
import { Sidebar } from './components/Sidebar'
import { Logo } from './components/ui'
import { Admin } from './pages/Admin'
import { BriefPage } from './pages/BriefPage'
import { Home } from './pages/Home'
import { HowItWorks } from './pages/HowItWorks'
import { Library } from './pages/Library'
import { Memory } from './pages/Memory'
import { RunPage } from './pages/RunPage'
import { RunProvider } from './run'
import { SettingsProvider, useSettings } from './settings'
import type { AppConfig } from './types'

function Shell() {
  const navigate = useNavigate()
  const location = useLocation()
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [navOpen, setNavOpen] = useState(false)
  const { userId } = useSettings()

  useEffect(() => {
    api.config().then(setConfig).catch(() => setConfig(null))
  }, [])

  const newBrief = useCallback(() => {
    navigate('/')
    setTimeout(() => window.dispatchEvent(new Event('focus-ask')), 50)
  }, [navigate])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        newBrief()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [newBrief])

  useEffect(() => {
    window.scrollTo(0, 0)
    setNavOpen(false)
    if (!location.pathname.startsWith('/admin')) void api.visit(userId, location.pathname)
  }, [location.pathname, userId])

  return (
    <div className={`shell ${navOpen ? 'nav-open' : ''}`}>
      <Sidebar onNavigate={() => setNavOpen(false)} />
      {navOpen && <div className="scrim" onClick={() => setNavOpen(false)} />}
      <div className="main">
        <div className="mobilebar">
          <button className="icon-btn" onClick={() => setNavOpen(true)} aria-label="Open navigation"><Menu size={18} /></button>
          <Logo />
          <span className="logo-name">Talent Scout</span>
        </div>
        <div className="topbar">
          <button type="button" className="searchbtn" onClick={newBrief}>
            <Search size={16} />
            <span>New brief</span>
            <kbd>Ctrl K</kbd>
          </button>
        </div>
        <main className="container">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/run" element={<RunPage />} />
            <Route path="/briefs" element={<Library />} />
            <Route path="/briefs/:root/:name" element={<BriefPage />} />
            <Route path="/memory" element={<Memory config={config} />} />
            <Route path="/how" element={<HowItWorks />} />
            <Route path="/admin" element={<Admin />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          <div className="footnote">Demo usage is logged.</div>
        </main>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <SettingsProvider>
        <RunProvider>
          <Shell />
        </RunProvider>
      </SettingsProvider>
    </BrowserRouter>
  )
}

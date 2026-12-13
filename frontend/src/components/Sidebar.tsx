import { Brain, Database, FolderOpen, ListChecks, Moon, Radar, Search, Sun, Workflow } from 'lucide-react'
import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import { useRun } from '../run'
import { cleanUser, useSettings } from '../settings'
import type { AppConfig } from '../types'
import { Logo, Switch } from './ui'

const NAV = [
  { to: '/', label: 'Research', icon: Search, end: true },
  { to: '/run', label: 'Current brief', icon: Radar, end: false },
  { to: '/briefs', label: 'Briefs', icon: FolderOpen, end: false },
  { to: '/memory', label: 'Memory', icon: Brain, end: false },
  { to: '/how', label: 'How it works', icon: Workflow, end: false },
]

export function Sidebar({ config, onNavigate }: { config: AppConfig | null; onNavigate: () => void }) {
  const run = useRun()
  const settings = useSettings()
  const [editing, setEditing] = useState(false)
  const dark = settings.theme === 'dark'

  return (
    <aside className="sidebar">
      <NavLink to="/" className="logo" onClick={onNavigate}>
        <Logo />
        <span>
          <span className="logo-name">Talent Scout</span>
          <span className="logo-sub">Workspace</span>
        </span>
      </NavLink>

      <nav className="side-nav">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) => `${isActive ? 'active' : ''} ${to === '/run' && run.status === 'idle' ? 'disabled' : ''}`}
          >
            <Icon size={18} strokeWidth={1.8} />
            <span>{label}</span>
            {to === '/run' && ['running', 'paused', 'done'].includes(run.status) && <span className={`live ${run.status}`} />}
          </NavLink>
        ))}
      </nav>

      <div className="side-bottom">
        {config && (
          <div className="side-row" title={config.offline ? 'ADZUNA_CACHE_ONLY is on: no Adzuna calls are made' : 'Searches call the Adzuna API'}>
            <Database size={18} strokeWidth={1.8} />
            <span>Job data</span>
            <span className="mode">
              <span className="dot" style={{ background: config.offline ? 'var(--warn)' : 'var(--good)' }} />
              {config.offline ? 'Offline' : 'Live'}
            </span>
          </div>
        )}
        <label className="side-row">
          <ListChecks size={18} strokeWidth={1.8} />
          <span>Review plan first</span>
          <Switch on={settings.reviewPlan} onChange={(reviewPlan) => settings.update({ reviewPlan })} label="Review the search plan before searching" />
        </label>
        <button type="button" className="side-row side-button" onClick={() => settings.update({ theme: dark ? 'light' : 'dark' })}>
          {dark ? <Sun size={18} strokeWidth={1.8} /> : <Moon size={18} strokeWidth={1.8} />}
          <span>{dark ? 'Light theme' : 'Dark theme'}</span>
        </button>

        <div className="side-user" onClick={() => setEditing(true)} title="Preferences are remembered per user">
          <span className="avatar">{settings.userId.slice(0, 2).toUpperCase()}</span>
          {editing ? (
            <input
              autoFocus
              className="input"
              defaultValue={settings.userId}
              aria-label="User name"
              onBlur={(e) => {
                settings.update({ userId: cleanUser(e.target.value) })
                setEditing(false)
              }}
              onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
            />
          ) : (
            <span>
              <span className="side-user-name">{settings.userId}</span>
              <span className="side-user-sub">switch user</span>
            </span>
          )}
        </div>
      </div>
    </aside>
  )
}

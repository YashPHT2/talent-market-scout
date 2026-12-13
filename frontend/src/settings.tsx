import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

export interface Settings {
  userId: string
  reviewPlan: boolean
  theme: 'dark' | 'light'
}

interface SettingsApi extends Settings {
  update: (patch: Partial<Settings>) => void
}

const KEY = 'talent-scout.settings'
const DEFAULTS: Omit<Settings, 'userId'> = { reviewPlan: false, theme: 'dark' }

function newVisitor(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(4))
  return `guest-${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')}`
}

function load(): Settings {
  let saved: Partial<Settings> = {}
  try {
    saved = JSON.parse(localStorage.getItem(KEY) ?? '{}')
  } catch {
    saved = {}
  }
  const userId = saved.userId && saved.userId !== 'default' ? saved.userId : newVisitor()
  return { ...DEFAULTS, ...saved, userId }
}

const SettingsContext = createContext<SettingsApi | null>(null)

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(load)

  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(settings))
    document.documentElement.dataset.theme = settings.theme
  }, [settings])

  const update = (patch: Partial<Settings>) => setSettings((s) => ({ ...s, ...patch }))
  return <SettingsContext.Provider value={{ ...settings, update }}>{children}</SettingsContext.Provider>
}

export function useSettings(): SettingsApi {
  const value = useContext(SettingsContext)
  if (!value) throw new Error('useSettings must be used inside SettingsProvider')
  return value
}

export function cleanUser(name: string): string {
  const cleaned = name.trim().replace(/[^\w.-]/g, '').slice(0, 64)
  return cleaned || newVisitor()
}

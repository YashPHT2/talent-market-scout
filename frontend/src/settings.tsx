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
const DEFAULTS: Settings = { userId: 'default', reviewPlan: false, theme: 'dark' }

function load(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return DEFAULTS
  }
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
  const cleaned = name.trim().replace(/[^\w.-]/g, '')
  return cleaned || 'default'
}

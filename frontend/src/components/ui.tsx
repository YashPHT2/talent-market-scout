import { ChevronDown, FileSearch } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Confidence } from '../types'

export function Logo() {
  return (
    <span className="logo-mark" aria-hidden="true">
      <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
        <rect x="2" y="10" width="3" height="6" rx="1" fill="currentColor" />
        <rect x="7.5" y="6" width="3" height="10" rx="1" fill="currentColor" />
        <rect x="13" y="2" width="3" height="14" rx="1" fill="currentColor" />
      </svg>
    </span>
  )
}

export function PageHead({ eyebrow, title, sub, right }: { eyebrow: string; title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1 className="page-title display">{title}</h1>
        {sub && <div className="page-sub">{sub}</div>}
      </div>
      {right}
    </div>
  )
}

export function SectionHead({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) {
  return (
    <div className="section-head">
      <div>
        <div className="section-title display">{title}</div>
        {sub && <div className="section-sub">{sub}</div>}
      </div>
      {right && <div className="section-actions">{right}</div>}
    </div>
  )
}

export function Empty({ title, sub, action }: { title: string; sub: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <FileSearch size={30} strokeWidth={1.5} className="muted" />
      <div className="empty-title">{title}</div>
      <div className="empty-sub">{sub}</div>
      {action}
    </div>
  )
}

export function ConfidencePill({ level, label }: { level: Confidence; label?: string }) {
  return <span className={`pill ${level}`}>{label ?? level}</span>
}

export function Switch({ on, onChange, label }: { on: boolean; onChange: (on: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className={`switch ${on ? 'on' : ''}`} onClick={() => onChange(!on)} />
}

export function Select<T extends string>({ value, options, onChange, label }: { value: T; options: T[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="select-wrap">
      <select className="select" value={value} aria-label={label} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
      <ChevronDown size={16} />
    </div>
  )
}

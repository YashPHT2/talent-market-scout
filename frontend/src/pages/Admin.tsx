import { Lock, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Empty, PageHead } from '../components/ui'
import type { AdminOverview } from '../types'

const KEY = 'talent-scout.admin'

function when(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function Admin() {
  const [token, setToken] = useState(() => sessionStorage.getItem(KEY) ?? '')
  const [typed, setTyped] = useState('')
  const [data, setData] = useState<AdminOverview | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    if (!token) return
    api.admin(token)
      .then((d) => {
        setData(d)
        setError(null)
      })
      .catch((e: Error) => {
        setData(null)
        setError(e.message)
        sessionStorage.removeItem(KEY)
        setToken('')
      })
  }, [token])
  useEffect(load, [load])

  const unlock = (e: FormEvent) => {
    e.preventDefault()
    if (!typed.trim()) return
    sessionStorage.setItem(KEY, typed.trim())
    setToken(typed.trim())
    setTyped('')
  }

  if (!token || !data) {
    return (
      <>
        <PageHead eyebrow="Admin" title="Visitor activity" sub="Private. Enter the admin password to continue." />
        <form className="card" onSubmit={unlock} style={{ maxWidth: 460 }}>
          <div className="card-label"><Lock size={14} /> Admin password</div>
          <input className="input" type="password" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="Admin password" />
          {error && <div className="note" style={{ color: 'var(--bad)', marginTop: 10 }}>{error}</div>}
          <button className="btn primary" type="submit" style={{ marginTop: 14 }}>Unlock</button>
        </form>
      </>
    )
  }

  const t = data.totals
  const cards = [
    { k: 'Visitors', v: t.visitors },
    { k: 'Page views', v: t.page_views },
    { k: 'Runs started', v: t.runs },
    { k: 'Briefs finished', v: t.briefs },
  ]

  return (
    <>
      <PageHead
        eyebrow="Admin"
        title="Visitor activity"
        sub="Who opened the app and what they asked. Visitors are per-browser IDs; networks are scrambled, not raw addresses."
        right={<button className="btn" onClick={load}><RefreshCw size={15} /> Refresh</button>}
      />
      <div className="grid4">
        {cards.map((c) => (
          <div className="metric" key={c.k}>
            <div className="metric-k">{c.k}</div>
            <div className="metric-v display">{c.v}</div>
          </div>
        ))}
      </div>

      <div className="section-head" style={{ marginTop: 26 }}>
        <div>
          <div className="section-title">Runs</div>
          <div className="section-sub">Newest first, with every question the agent asked and the answer given.</div>
        </div>
      </div>
      {data.runs.length === 0 ? (
        <div className="card"><Empty title="No runs yet" sub="Runs appear here as soon as someone starts one." /></div>
      ) : (
        <div className="scroll">
          <table className="ptable">
            <thead>
              <tr><th>When</th><th>Visitor</th><th>Asked</th><th>Questions and answers</th><th>Result</th></tr>
            </thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.run_id}>
                  <td className="muted nowrap">{when(r.started)}</td>
                  <td>{r.visitor}<div className="row-sub">network {r.network || '—'}</div></td>
                  <td>{r.request}</td>
                  <td className="muted">
                    {r.qa.length === 0 ? '—' : r.qa.map((x, i) => <div key={i}>{x.question} <b style={{ color: 'var(--text)' }}>{x.answer}</b></div>)}
                  </td>
                  <td className="nowrap">
                    {r.status}
                    {r.brief_id && <div><Link className="link" to={`/briefs/${r.brief_id}`}>open brief</Link></div>}
                    {r.error && <div className="row-sub" style={{ whiteSpace: 'normal' }}>{r.error}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="section-head">
        <div>
          <div className="section-title">Page views</div>
          <div className="section-sub">The last {data.views.length} pages opened.</div>
        </div>
      </div>
      {data.views.length === 0 ? (
        <div className="card"><Empty title="No page views yet" sub="A view is recorded each time someone opens a page." /></div>
      ) : (
        <div className="scroll" style={{ maxHeight: 360 }}>
          <table className="ptable">
            <thead><tr><th>When</th><th>Visitor</th><th>Network</th><th>Page</th></tr></thead>
            <tbody>
              {data.views.map((v, i) => (
                <tr key={i}><td className="muted nowrap">{when(v.at)}</td><td>{v.visitor}</td><td className="muted">{v.network || '—'}</td><td>{v.path}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

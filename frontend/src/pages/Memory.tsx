import { Trash } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { PageHead } from '../components/ui'
import { useSettings } from '../settings'
import type { AppConfig, Preferences } from '../types'

export function Memory({ config }: { config: AppConfig | null }) {
  const { userId } = useSettings()
  const [prefs, setPrefs] = useState<Preferences | null>(null)

  const load = useCallback(() => {
    api.preferences(userId).then(setPrefs).catch(() => setPrefs(null))
  }, [userId])
  useEffect(load, [load])

  const p = prefs?.preferences
  const country = config?.countries.find((c) => c.code === p?.usual_country)?.name
  const cards = [
    { k: 'Pay period', v: p?.pay_period ? `per ${p.pay_period}` : 'not set', why: 'Ask once for monthly salaries and later briefs show monthly pay.' },
    { k: 'Currency', v: p?.currency ?? 'not set', why: 'Remembered, but pay stays in the local currency: only Adzuna data is used, so there is no exchange-rate source.' },
    { k: 'Usual country', v: country ?? 'not set', why: 'Helps resolve place names that exist in several countries, such as Cambridge.' },
  ]

  return (
    <>
      <PageHead
        eyebrow="Long-term memory"
        title="What the agent remembers"
        sub={<>Saved per user in a LangGraph Store, kept between runs. You are <b>{userId}</b>; switch user at the bottom of the sidebar.</>}
      />
      <div className="cards3">
        {cards.map((c) => (
          <div className="card" key={c.k}>
            <div className="metric-k">{c.k}</div>
            <div className="pref-v display">{c.v}</div>
            <div className="note">{c.why}</div>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 18, display: 'flex', gap: 12, alignItems: 'center' }}>
        <button className="btn" disabled={!prefs?.saved} onClick={() => api.forget(userId).then(load)}>
          <Trash size={15} /> Forget my preferences
        </button>
        <span className="note">{prefs?.saved ? 'Applied preferences are listed in each brief’s run notes.' : 'Nothing saved yet for this user.'}</span>
      </div>
    </>
  )
}

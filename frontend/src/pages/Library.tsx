import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { BriefsTable } from '../components/BriefsTable'
import { PageHead, Select } from '../components/ui'
import type { BriefSummary, Outlook } from '../types'

type Filter = 'All outlooks' | Outlook

export function Library() {
  const [briefs, setBriefs] = useState<BriefSummary[] | null>(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('All outlooks')

  useEffect(() => {
    api.briefs().then(setBriefs).catch(() => setBriefs([]))
  }, [])

  const q = query.toLowerCase()
  const shown = (briefs ?? []).filter(
    (b) => (filter === 'All outlooks' || b.outlook === filter) && (!q || `${b.role} ${b.location} ${b.country_name}`.toLowerCase().includes(q)),
  )

  return (
    <>
      <PageHead eyebrow="Library" title="Briefs" sub="Every brief you have run, plus the two submitted samples." />
      <div className="toolbar">
        <div className="field" style={{ maxWidth: 380, flex: 1 }}>
          <Search size={16} />
          <input className="input" placeholder="Search role, city or country" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <Select label="Filter by outlook" value={filter} options={['All outlooks', 'Favourable', 'Competitive', 'Hard to fill']} onChange={setFilter} />
        <span className="muted" style={{ marginLeft: 'auto' }}>{shown.length} briefs</span>
      </div>
      <BriefsTable briefs={shown} loading={briefs === null} />
    </>
  )
}

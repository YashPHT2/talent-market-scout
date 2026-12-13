import { ChevronRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { shortDate } from '../format'
import type { BriefSummary } from '../types'
import { OutlookBadge, payLabel } from './BriefCards'
import { Empty } from './ui'

export function BriefsTable({ briefs, loading, empty }: { briefs: BriefSummary[]; loading?: boolean; empty?: ReactNode }) {
  const navigate = useNavigate()
  return (
    <div className="table">
      <div className="table-row table-head">
        <span>Brief</span>
        <span>Outlook</span>
        <span>Postings</span>
        <span>Median pay</span>
        <span>Created</span>
        <span />
      </div>
      {loading ? (
        <div className="empty muted">Loading…</div>
      ) : briefs.length === 0 ? (
        (empty ?? <Empty title="No briefs match" sub="Run a brief from the Research page." />)
      ) : (
        <div className="table-body">
          {briefs.map((b) => (
            <div key={b.id} className="table-row" role="link" tabIndex={0} onClick={() => navigate(`/briefs/${b.id}`)} onKeyDown={(e) => e.key === 'Enter' && navigate(`/briefs/${b.id}`)}>
              <div>
                <div className="row-title">{b.role} · {b.location}</div>
                <div className="row-sub">{b.country_name} · {b.source === 'sample' ? 'submitted sample' : 'your run'}</div>
              </div>
              <span><OutlookBadge rating={b.outlook} /></span>
              <span>{b.relevant_postings}</span>
              <span>{payLabel(b)}</span>
              <span className="muted">{shortDate(b.created)}</span>
              <ChevronRight size={17} className="faint" />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

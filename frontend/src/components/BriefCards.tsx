import { useNavigate } from 'react-router-dom'
import { OUTLOOK_COLOUR, money, shortDate } from '../format'
import type { BriefSummary } from '../types'

export function OutlookBadge({ rating }: { rating: BriefSummary['outlook'] }) {
  return (
    <span className="outlook-badge" style={{ ['--c' as string]: OUTLOOK_COLOUR[rating] }}>
      <span className="dot" style={{ background: OUTLOOK_COLOUR[rating] }} />
      {rating}
    </span>
  )
}

export function payLabel(b: BriefSummary): string {
  return b.median_pay != null ? `${money(b.median_pay, b.currency)}/${b.pay_period === 'month' ? 'mo' : 'yr'}` : '—'
}

export function BriefCards({ briefs }: { briefs: BriefSummary[] }) {
  const navigate = useNavigate()
  return (
    <div className="cards3">
      {briefs.map((b) => (
        <button key={b.id} className="bcard" style={{ ['--strip' as string]: OUTLOOK_COLOUR[b.outlook] }} onClick={() => navigate(`/briefs/${b.id}`)}>
          <div className="bcard-title">{b.role}</div>
          <div className="bcard-sub">{b.location}, {b.country_name} · {shortDate(b.created)}</div>
          <div className="bcard-stats">
            <span><b>{b.relevant_postings}</b>postings</span>
            <span><b>{payLabel(b)}</b>median pay</span>
            <span><b style={{ color: OUTLOOK_COLOUR[b.outlook] }}>{b.outlook}</b>outlook</span>
          </div>
        </button>
      ))}
    </div>
  )
}

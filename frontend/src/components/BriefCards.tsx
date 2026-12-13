import { OUTLOOK_COLOUR, money } from '../format'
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

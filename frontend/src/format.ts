import type { Outlook, Period } from './types'

const SYMBOLS: Record<string, string> = {
  USD: '$', GBP: '£', EUR: '€', INR: '₹', AUD: 'A$', CAD: 'C$', NZD: 'NZ$', SGD: 'S$',
  ZAR: 'R', BRL: 'R$', MXN: 'MX$', CHF: 'CHF ', PLN: 'PLN ',
}

export function money(value: number | null | undefined, currency: string): string {
  if (value == null) return 'n/a'
  const symbol = SYMBOLS[currency] ?? `${currency} `
  if (currency === 'INR' && value >= 100_000) return `${symbol}${(value / 100_000).toFixed(1)}L`
  if (value >= 10_000) return `${symbol}${Math.round(value / 1000).toLocaleString('en')}k`
  return `${symbol}${Math.round(value).toLocaleString('en')}`
}

export function perPeriod(annual: number | null | undefined, period: Period): number | null {
  if (annual == null) return null
  return period === 'month' ? annual / 12 : annual
}

export function pct(part: number, whole: number): number {
  return whole ? Math.round((100 * part) / whole) : 0
}

export function shortDate(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso.slice(0, 10) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const OUTLOOK_COLOUR: Record<Outlook, string> = {
  Favourable: 'var(--good)',
  Competitive: 'var(--warn)',
  'Hard to fill': 'var(--bad)',
  'Insufficient data': 'var(--low)',
}

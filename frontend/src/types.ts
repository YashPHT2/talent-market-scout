export type Confidence = 'High' | 'Medium' | 'Low'
export type Outlook = 'Favourable' | 'Competitive' | 'Hard to fill' | 'Insufficient data'
export type Period = 'year' | 'month'

export interface CountShare { name: string; count: number; share: number }

export interface SalaryStats {
  basis: string
  currency: string
  sample_size: number
  median: number | null
  p25: number | null
  p75: number | null
  unreadable?: number
  units_unreliable?: boolean
}

export interface MarketStats {
  currency: string
  window_days: number
  postings_fetched: number
  postings_analysed: number
  relevant_postings: number
  skills_base: number
  adzuna_total_matches: number | null
  dated_postings: number
  posted_last_7_days: number
  median_age_days: number | null
  distinct_employers: number
  top_employers: CountShare[]
  pay_disclosed: number
  pay_estimated_only: number
  pay_missing: number
  salary_listed: SalaryStats
  salary_estimated: SalaryStats
  hourly_contract_rates: number
  top_skills: CountShare[]
  seniority_mix: CountShare[]
  work_mode_mix: CountShare[]
  top_titles: CountShare[]
}

export interface Evidence {
  id: string
  topic: string
  statement: string
  postings_behind: number
  confidence: Confidence
  confidence_reason: string
}

export interface Insight {
  topic: string
  finding: string
  confidence: Confidence
  postings_behind: number
  evidence_ids: string[]
  confidence_reason: string
}

export interface SalaryBand {
  currency: string
  period: Period
  low: number | null
  median: number | null
  high: number | null
  basis: string
  confidence: Confidence
  display: string
}

export interface QAPair { round: number; question: string; answer: string }

export interface SearchPlan {
  title_variants: string[]
  where: string
  title_only: boolean
  max_days_old: number
  target_postings: number
  rationale: string
}

export interface MarketBrief {
  role: string
  location: string
  country: string | null
  currency: string
  pay_period: Period
  window_days: number
  summary: string
  insights: Insight[]
  recommendations: {
    job_title: string
    title_reason: string
    salary_band: SalaryBand
    lead_skills: string[]
    advice: string[]
  }
  hiring_outlook: { rating: Outlook; reason: string; score: number; signals: string[] }
  evidence: Evidence[]
  stats: MarketStats
  run_notes: {
    questions_asked: QAPair[]
    assumptions: string[]
    preferences_used: string[]
    search_plan: SearchPlan | null
    searches: string[]
    adzuna_calls: number
    postings_fetched: number
    postings_analysed: number
    relevant_postings: number
    events: string[]
    fact_check: string[]
    model: string
    generated_at: string
    duration_seconds: number | null
    llm_calls: number
    input_tokens: number
    output_tokens: number
  }
}

export interface BriefSummary {
  id: string
  source: 'sample' | 'run'
  role: string
  location: string
  country: string | null
  country_name: string
  outlook: Outlook
  relevant_postings: number
  employers: number
  top_skills: string[]
  summary: string
  median_pay: number | null
  currency: string
  pay_period: Period
  created: string
}

export type PostingRow = Record<string, string>

export interface BriefDetail {
  id: string
  source: 'sample' | 'run'
  brief: MarketBrief
  postings: PostingRow[]
}

export interface Question { question: string; why: string; options: string[] }

export type Pause =
  | { kind: 'clarification'; round: number; request: string; ambiguities: string[]; questions: Question[] }
  | { kind: 'plan_review'; plan: SearchPlan; text: string }

export type RunEvent =
  | { type: 'run'; run_id: string; request: string }
  | { type: 'progress'; node: string; line: string }
  | { type: 'pause'; pause: Pause }
  | { type: 'done'; brief_id: string }
  | { type: 'error'; message: string }

export interface RunSnapshot {
  run_id: string
  request: string
  status: 'running' | 'paused' | 'done' | 'error' | 'stopped'
  pause: Pause | null
  error: string | null
  brief_id: string | null
  log: { node: string; line: string }[]
}

export interface AppConfig {
  offline: boolean
  model: string
  fallback_model: string | null
  min_postings: number
  batch_size: number
  countries: { code: string; name: string; currency: string }[]
}

export interface Preferences {
  user_id: string
  saved: boolean
  preferences: { currency: string | null; pay_period: Period | null; usual_country: string | null }
}

export interface AdminRun {
  run_id: string
  started: string
  finished: string | null
  visitor: string
  network: string
  request: string
  status: string
  brief_id: string | null
  error: string | null
  qa: { question: string; answer: string }[]
}

export interface AdminOverview {
  totals: { page_views: number; visitors: number; runs: number; briefs: number }
  runs: AdminRun[]
  views: { at: string; visitor: string; network: string; path: string }[]
}

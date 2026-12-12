import { ExternalLink, FileBraces, FileText, Search, Sheet } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api'
import { OUTLOOK_COLOUR, money, pct, perPeriod } from '../format'
import type { BriefDetail, CountShare, MarketBrief, PostingRow } from '../types'
import { ConfidencePill } from './ui'

const TABS = ['Evidence', 'Skills', 'Employers', 'Postings', 'Run notes'] as const
type Tab = (typeof TABS)[number]

export function BriefView({ detail }: { detail: BriefDetail }) {
  const { brief } = detail
  const [tab, setTab] = useState<Tab>('Evidence')
  return (
    <div>
      <Metrics brief={brief} />
      <div className="card">
        <div className="card-label">Summary</div>
        <div className="summary">{brief.summary}</div>
      </div>
      <div className="cols">
        <Insights brief={brief} />
        <div>
          <Recommendations brief={brief} />
          <OutlookCard brief={brief} />
        </div>
      </div>

      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={`tab ${tab === t ? 'on' : ''}`} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      {tab === 'Evidence' && <EvidenceList brief={brief} />}
      {tab === 'Skills' && <Bars title={`Most requested skills · ${brief.stats.skills_base} analysed postings`} items={brief.stats.top_skills} base={brief.stats.skills_base} note="Counted once per posting. Adzuna cuts ads to 500 characters, so these shares are lower bounds." />}
      {tab === 'Employers' && <Bars title={`Most active employers · ${brief.stats.distinct_employers} hiring`} items={brief.stats.top_employers} base={brief.stats.relevant_postings} note="Spelling variants of the same company (Oracle, Oracle Corporation) are merged." />}
      {tab === 'Postings' && <Postings rows={detail.postings} />}
      {tab === 'Run notes' && <RunNotes brief={brief} />}

      <div className="section-head" style={{ marginTop: 34 }}>
        <div>
          <div className="section-title">Download</div>
          <div className="section-sub">The brief as JSON and Markdown, and every posting behind the numbers.</div>
        </div>
      </div>
      <div className="downloads">
        <a className="btn" href={api.fileUrl(detail.id, 'brief.json')} download><FileBraces size={16} /> brief.json</a>
        <a className="btn" href={api.fileUrl(detail.id, 'brief.md')} download><FileText size={16} /> brief.md</a>
        <a className="btn" href={api.fileUrl(detail.id, 'postings.csv')} download><Sheet size={16} /> postings.csv</a>
      </div>
    </div>
  )
}

function Metrics({ brief }: { brief: MarketBrief }) {
  const s = brief.stats
  const band = brief.recommendations.salary_band
  const out = brief.hiring_outlook
  return (
    <div className="grid4">
      <div className="metric">
        <div className="metric-k">Hiring outlook</div>
        <div className="metric-v display" style={{ color: OUTLOOK_COLOUR[out.rating] }}>{out.rating}</div>
        <div className="metric-s">score {out.score} from demand signals</div>
      </div>
      <div className="metric">
        <div className="metric-k">Relevant postings</div>
        <div className="metric-v display">{s.relevant_postings}</div>
        <div className="metric-s">of {s.postings_fetched} fetched · last {s.window_days} days</div>
      </div>
      <div className="metric">
        <div className="metric-k">Median pay ({brief.pay_period})</div>
        <div className="metric-v display">{money(band.median, band.currency)}</div>
        <div className="metric-s">
          {band.median == null
            ? s.salary_listed.units_unreliable
              ? 'pay is listed in mixed or unknown units'
              : 'not enough salary data'
            : `${band.confidence} confidence · ${s.salary_listed.sample_size} employer pay bands`}
        </div>
      </div>
      <div className="metric">
        <div className="metric-k">Employers hiring</div>
        <div className="metric-v display">{s.distinct_employers}</div>
        <div className="metric-s">{s.pay_disclosed} of {s.relevant_postings} ads list pay</div>
      </div>
    </div>
  )
}

function Insights({ brief }: { brief: MarketBrief }) {
  return (
    <div className="card">
      <div className="card-label">Insights</div>
      {brief.insights.map((ins, i) => (
        <div className="insight" key={i}>
          <ConfidencePill level={ins.confidence} /> <span className="tag">{ins.topic.replace('_', ' ')}</span>
          <div className="insight-text">{ins.finding}</div>
          <div className="insight-meta">{ins.postings_behind} postings · {ins.evidence_ids.join(', ')} · {ins.confidence_reason}</div>
        </div>
      ))}
    </div>
  )
}

function Recommendations({ brief }: { brief: MarketBrief }) {
  const rec = brief.recommendations
  const band = rec.salary_band
  const period = band.period === 'month' ? 'per month' : 'per year'
  return (
    <div className="card">
      <div className="card-label">Recommendations</div>
      <div className="rec-k">Advertise as</div>
      <div className="rec-v">{rec.job_title}</div>
      <div className="note">{rec.title_reason}</div>
      <div className="rec-k">Salary band</div>
      {band.median != null ? (
        <>
          <div className="rec-v">{money(band.low, band.currency)} – {money(band.high, band.currency)} {period}</div>
          <div style={{ margin: '6px 0' }}><ConfidencePill level={band.confidence} label={`${band.confidence} confidence`} /></div>
          <div className="note">{band.basis}</div>
        </>
      ) : (
        <div className="note">{band.basis}</div>
      )}
      <div className="rec-k">Lead the job description with</div>
      <div className="chips">
        {rec.lead_skills.length ? rec.lead_skills.map((s) => <span key={s} className="skill">{s}</span>) : <span className="note">not enough skill data</span>}
      </div>
      {rec.advice.length > 0 && (
        <>
          <div className="rec-k">Ad tips</div>
          <ul className="bullets">{rec.advice.map((a, i) => <li key={i}>{a}</li>)}</ul>
        </>
      )}
    </div>
  )
}

function OutlookCard({ brief }: { brief: MarketBrief }) {
  const out = brief.hiring_outlook
  return (
    <div className="card">
      <div className="card-label">Hiring outlook</div>
      <div className="rating display" style={{ color: OUTLOOK_COLOUR[out.rating] }}>{out.rating}</div>
      <div className="note" style={{ marginTop: 8, color: 'var(--text-2)' }}>{out.reason}</div>
      <ul className="signals">{out.signals.map((s, i) => <li key={i}>{s}</li>)}</ul>
    </div>
  )
}

function EvidenceList({ brief }: { brief: MarketBrief }) {
  if (!brief.evidence.length) return <div className="card note">No facts: no postings were found.</div>
  return (
    <div className="card">
      <div className="card-label">Facts computed from the postings · every insight cites these</div>
      {brief.evidence.map((f) => (
        <div className="fact" key={f.id}>
          <span className="fact-id">{f.id}</span>
          <span><ConfidencePill level={f.confidence} /></span>
          <span>
            {f.statement}
            <div className="note" style={{ marginTop: 4 }}>{f.postings_behind} postings · {f.confidence_reason}</div>
          </span>
        </div>
      ))}
    </div>
  )
}

function Bars({ title, items, base, note }: { title: string; items: CountShare[]; base: number; note: string }) {
  if (!items.length) return <div className="card note">Nothing to show.</div>
  const top = Math.max(...items.map((i) => i.count))
  return (
    <div className="card">
      <div className="card-label">{title}</div>
      {items.map((i) => (
        <div className="bar" key={i.name}>
          <span>{i.name}</span>
          <div className="track"><div className="fill" style={{ width: `${(100 * i.count) / top}%` }} /></div>
          <span className="muted">{i.count} · {pct(i.count, base)}%</span>
        </div>
      ))}
      <div className="note" style={{ marginTop: 12 }}>{note}</div>
    </div>
  )
}

function Postings({ rows }: { rows: PostingRow[] }) {
  const [query, setQuery] = useState('')
  const [relevantOnly, setRelevantOnly] = useState(true)
  const shown = useMemo(() => {
    const q = query.toLowerCase()
    return rows.filter((r) => (!relevantOnly || r.relevant !== 'no') && (!q || `${r.title} ${r.company} ${r.skills}`.toLowerCase().includes(q)))
  }, [rows, query, relevantOnly])

  return (
    <div>
      <div className="toolbar">
        <div className="field" style={{ maxWidth: 360 }}>
          <Search size={16} />
          <input className="input" placeholder="Filter by title, company or skill" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <button className={`choice ${relevantOnly ? 'on' : ''}`} onClick={() => setRelevantOnly(!relevantOnly)}>Relevant only</button>
        <span className="muted" style={{ marginLeft: 'auto' }}>{shown.length} of {rows.length} postings</span>
      </div>
      <div className="scroll">
        <table className="ptable">
          <thead>
            <tr><th>Title</th><th>Company</th><th>Posted</th><th>Level</th><th>Salary</th><th>Skills</th><th /></tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id} className={r.relevant === 'no' ? 'irrelevant' : ''}>
                <td>{r.title}<div className="row-sub">{r.location}</div></td>
                <td>{r.company}</td>
                <td className="muted">{r.created}</td>
                <td className="muted">{r.seniority}</td>
                <td>{salaryCell(r)}</td>
                <td className="muted">{r.skills}</td>
                <td>{r.url && <a className="link" href={r.url} target="_blank" rel="noreferrer">open <ExternalLink size={13} /></a>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function salaryCell(r: PostingRow) {
  if (!r.salary_source) return <span className="faint">—</span>
  const lo = Number(r.salary_min) || null
  const hi = Number(r.salary_max) || null
  const label = r.salary_source.startsWith('adzuna') ? 'estimate' : r.salary_source.includes('hourly') ? 'hourly rate' : 'listed'
  return (
    <span>
      {lo ? Math.round(lo).toLocaleString('en') : ''}{hi && hi !== lo ? `–${Math.round(hi).toLocaleString('en')}` : ''}
      <div className="row-sub">{label}</div>
    </span>
  )
}

function RunNotes({ brief }: { brief: MarketBrief }) {
  const n = brief.run_notes
  const perRound: Record<number, number> = {}
  const qa = n.questions_asked.map((q) => {
    perRound[q.round] = (perRound[q.round] ?? 0) + 1
    return `Q${q.round}.${perRound[q.round]} ${q.question} → ${q.answer}`
  })
  const plan = n.search_plan
  const blocks: [string, string[], boolean?][] = [
    ['Questions asked', qa.length ? qa : ['None: the request was clear.']],
    ['Assumptions', n.assumptions],
    ['Saved preferences applied', n.preferences_used],
    ['Search plan', plan ? [`${plan.title_variants.join(', ')} in ${plan.where}, last ${plan.max_days_old} days, ${plan.title_only ? 'titles only' : 'titles and ad text'}, target ${plan.target_postings}`] : []],
    [`Adzuna calls (${n.adzuna_calls} live)`, n.searches, true],
    ['Postings', [`${n.postings_fetched} unique fetched, ${n.postings_analysed} read by the model, ${n.relevant_postings} relevant`]],
    ['Events', n.events],
    ['Fact check', n.fact_check],
    ['Model', [n.model]],
    ['Run', n.duration_seconds != null ? [`${Math.round(n.duration_seconds)} seconds (waiting for answers included), ${n.llm_calls} model calls, ${n.input_tokens.toLocaleString('en')} input and ${n.output_tokens.toLocaleString('en')} output tokens`] : []],
  ]
  return (
    <div className="card">
      {blocks.filter(([, items]) => items.length).map(([title, items, mono]) => (
        <div key={title} style={{ marginBottom: 16 }}>
          <div className="rec-k" style={{ marginTop: 0 }}>{title}</div>
          <ul className={`bullets ${mono ? 'mono' : ''}`}>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </div>
      ))}
      <div className="note">Median pay shown {brief.pay_period === 'month' ? 'per month' : 'per year'} in {brief.currency}. {perPeriod(1, brief.pay_period) !== 1 ? 'Monthly figures are annual pay divided by 12.' : ''}</div>
    </div>
  )
}

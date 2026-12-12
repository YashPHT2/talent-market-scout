import { ArrowRight, ArrowUpRight, Search, ShieldCheck } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { BriefCards, OutlookBadge, payLabel } from '../components/BriefCards'
import { Empty, SectionHead } from '../components/ui'
import { shortDate } from '../format'
import { useRun } from '../run'
import { useSettings } from '../settings'
import type { BriefSummary } from '../types'

const EXAMPLES = ['Data Analyst, Bangalore', 'Engineer, Texas', 'Data Analyst, Bangalore, monthly pay']

const FLOW = [
  { n: '01', t: 'Clarify', d: 'A vague request gets one to three questions. The run pauses until you answer.' },
  { n: '02', t: 'Search', d: 'The model chooses Adzuna searches within a call budget, and broadens them if too few ads come back.' },
  { n: '03', t: 'Analyse', d: 'Batches of ads are read in parallel. Python computes every count, median and share.' },
  { n: '04', t: 'Brief', d: 'Findings cite numbered facts with confidence levels, and come with a hiring outlook.' },
]

export function Home() {
  const run = useRun()
  const settings = useSettings()
  const navigate = useNavigate()
  const input = useRef<HTMLInputElement>(null)
  const [text, setText] = useState('')
  const [briefs, setBriefs] = useState<BriefSummary[] | null>(null)

  useEffect(() => {
    api.briefs().then(setBriefs).catch(() => setBriefs([]))
  }, [])

  useEffect(() => {
    const focus = () => input.current?.focus()
    window.addEventListener('focus-ask', focus)
    return () => window.removeEventListener('focus-ask', focus)
  }, [])

  const research = (request: string) => {
    if (!request.trim()) return
    run.start(request.trim())
    navigate('/run')
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    research(text)
  }

  const latest = briefs?.[0]

  return (
    <>
      <section className="intro">
        <div>
          <span className="kicker"><ShieldCheck size={15} /> Evidence-backed hiring research</span>
          <h1 className="display">Hiring market briefs, built from <em>live job ads</em>.</h1>
          <p className="lede">
            Name a role and a place. The agent asks what it needs, gathers real postings, and returns pay, skills,
            demand and a hiring outlook, with every number traced to the ads behind it.
          </p>
          <form className="askbox" onSubmit={submit}>
            <div className="field">
              <Search size={18} />
              <input ref={input} className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Role and location, e.g. Data Analyst, Bangalore" aria-label="Hiring request" />
            </div>
            <button className="btn primary lg" type="submit" disabled={!text.trim()}>
              Research <ArrowRight size={17} />
            </button>
          </form>
          <div className="examples">
            <span className="label">Try:</span>
            {EXAMPLES.map((e) => (
              <button key={e} className="example" onClick={() => research(e)}>{e}</button>
            ))}
          </div>
          {settings.reviewPlan && <div className="note-line">Plan review is on: you approve the search before any ad is fetched.</div>}
        </div>

        {latest ? (
          <div className="preview">
            <div className="preview-top">
              <span>Latest brief · {shortDate(latest.created)}</span>
              <OutlookBadge rating={latest.outlook} />
            </div>
            <h3 className="display">{latest.role}, {latest.location}</h3>
            <div className="note">{latest.country_name}</div>
            <div className="stat3">
              <div className="stat"><div className="stat-k">Relevant postings</div><div className="stat-v display">{latest.relevant_postings}</div></div>
              <div className="stat"><div className="stat-k">Median pay</div><div className="stat-v display">{payLabel(latest)}</div></div>
              <div className="stat"><div className="stat-k">Employers</div><div className="stat-v display">{latest.employers}</div></div>
            </div>
            {latest.top_skills.length > 0 && (
              <div className="chips" style={{ marginBottom: 18 }}>
                {latest.top_skills.map((s) => <span key={s} className="skill">{s}</span>)}
              </div>
            )}
            <button className="link" onClick={() => navigate(`/briefs/${latest.id}`)}>Open this brief <ArrowUpRight size={15} /></button>
          </div>
        ) : (
          <div className="preview">
            {briefs === null ? <div className="note">Loading…</div> : <Empty title="No briefs yet" sub="Your first brief will appear here." />}
          </div>
        )}
      </section>

      <SectionHead
        title="Recent briefs"
        sub="Open one to see its evidence, postings and run notes."
        right={<button className="link" onClick={() => navigate('/briefs')}>View all <ArrowRight size={14} /></button>}
      />
      {briefs && briefs.length > 0 ? <BriefCards briefs={briefs.slice(0, 6)} /> : <div className="card"><Empty title="No briefs yet" sub="Run your first one above." /></div>}

      <SectionHead title="How a brief is made" sub="Four steps, each one a part of the agent's graph." right={<button className="link" onClick={() => navigate('/how')}>See the graph <ArrowRight size={14} /></button>} />
      <div className="flow">
        {FLOW.map((f) => (
          <div className="flow-step" key={f.n}>
            <div className="flow-num">{f.n}</div>
            <div className="flow-title">{f.t}</div>
            <div className="flow-text">{f.d}</div>
          </div>
        ))}
      </div>
    </>
  )
}

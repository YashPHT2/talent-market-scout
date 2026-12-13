import { ArrowRight, FileText, Layers, MessageSquare, Plus, Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { BriefsTable } from '../components/BriefsTable'
import { Empty, SectionHead } from '../components/ui'
import { useRun } from '../run'
import { useSettings } from '../settings'
import type { BriefSummary } from '../types'

const EXAMPLES = ['Data Analyst, Bangalore', 'Engineer, Texas', 'Data Analyst, Bangalore, monthly pay']

const FLOW = [
  { icon: MessageSquare, label: 'Clarify', t: 'Asks before it searches.', d: 'A vague request gets one to three questions. The run pauses until you answer.' },
  { icon: Search, label: 'Search', t: 'Finds the real ads.', d: 'The model chooses Adzuna searches within a call budget, and broadens them if too few come back.' },
  { icon: Layers, label: 'Analyse', t: 'Reads every posting.', d: 'Batches of ads are read in parallel. Python computes every count, median and share.' },
  { icon: FileText, label: 'Brief', t: 'Shows its evidence.', d: 'Findings cite numbered facts with confidence levels, and come with a hiring outlook.' },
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
  const focusAsk = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
    input.current?.focus()
  }

  return (
    <>
      <section className="hero">
        <h1 className="display">Know the market before you hire.</h1>
        <p className="lede">Name a role and a place. Get pay, skills, demand and a hiring outlook, traced to real job ads.</p>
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
          <span className="label">Try</span>
          {EXAMPLES.map((e) => (
            <button key={e} className="example" onClick={() => research(e)}>{e}</button>
          ))}
        </div>
        {settings.reviewPlan && <div className="note-line">Plan review is on: you approve the search before any ad is fetched.</div>}
      </section>

      <SectionHead
        title="Recent briefs"
        sub="Your saved briefs."
        right={
          <>
            <button className="btn" onClick={() => navigate('/briefs')}>All briefs</button>
            <button className="btn primary" onClick={focusAsk}>New brief <Plus size={16} /></button>
          </>
        }
      />
      <BriefsTable
        briefs={(briefs ?? []).slice(0, 5)}
        loading={briefs === null}
        empty={<Empty title="No briefs yet" sub="Your briefs will appear here." action={<button className="btn primary" onClick={focusAsk}>New brief <Plus size={16} /></button>} />}
      />

      <SectionHead
        title="How a brief is made"
        sub="Four steps, each one a part of the agent's graph."
        right={<button className="link" onClick={() => navigate('/how')}>See the graph <ArrowRight size={14} /></button>}
      />
      <div className="tcards">
        {FLOW.map(({ icon: Icon, label, t, d }) => (
          <button className="tcard" key={label} onClick={() => navigate('/how')}>
            <div className="tcard-top">
              <span className="tcard-icon"><Icon size={17} strokeWidth={1.8} /></span>
              <span className="tcard-label">{label}</span>
              <ArrowRight size={15} className="tcard-arrow" />
            </div>
            <div className="tcard-title">{t}</div>
            <div className="tcard-text">{d}</div>
          </button>
        ))}
      </div>
    </>
  )
}

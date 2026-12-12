import { ArrowRight, Check, Cpu, Database, Expand, FileText, Gauge, ListChecks, LoaderCircle, Map as MapIcon, Pencil, Search, UserRound } from 'lucide-react'
import { useState, type ComponentType } from 'react'
import type { Step } from '../run'
import type { Pause, SearchPlan } from '../types'

const NODE: Record<string, { label: string; icon: ComponentType<{ size?: number }> }> = {
  intake: { label: 'Understanding the request', icon: UserRound },
  clarify: { label: 'Your answers', icon: ListChecks },
  plan_search: { label: 'Planning the search', icon: MapIcon },
  review_plan: { label: 'Plan review', icon: Pencil },
  search_agent: { label: 'Choosing searches', icon: Search },
  run_tools: { label: 'Fetching job ads from Adzuna', icon: Database },
  check_coverage: { label: 'Enough postings?', icon: Gauge },
  broaden: { label: 'Broadening the search', icon: Expand },
  analyse_batch: { label: 'Reading the ads (parallel batches)', icon: Cpu },
  merge_analysis: { label: 'Computing the numbers', icon: ListChecks },
  write_brief: { label: 'Writing the brief', icon: FileText },
}

export function Progress({ steps, running }: { steps: Step[]; running: boolean }) {
  const groups: { node: string; lines: string[] }[] = []
  for (const s of steps) {
    const last = groups[groups.length - 1]
    if (last && last.node === s.node) last.lines.push(s.line)
    else groups.push({ node: s.node, lines: [s.line] })
  }
  return (
    <div className="card">
      <div className="card-label">
        {running ? <LoaderCircle size={14} className="spin" /> : <Check size={14} />} What the agent is doing
      </div>
      <div className="steps">
        {groups.map((g, i) => {
          const meta = NODE[g.node] ?? { label: g.node, icon: ListChecks }
          const Icon = meta.icon
          return (
            <div key={i} className={`step ${running && i === groups.length - 1 ? 'last' : ''}`}>
              <div className="step-icon"><Icon size={15} /></div>
              <div>
                <div className="step-title">{meta.label}</div>
                <div className="step-lines">
                  {g.lines.map((line, j) => (
                    <div key={j} className={`step-line ${line.startsWith(' ') ? 'sub' : ''} ${line.trim().startsWith('!') ? 'err' : ''}`}>{line.trim()}</div>
                  ))}
                </div>
              </div>
            </div>
          )
        })}
        {running && groups.length === 0 && <div className="note">Starting…</div>}
      </div>
    </div>
  )
}

const OTHER = 'Other…'

export function QuestionCard({ pause, onSubmit }: { pause: Extract<Pause, { kind: 'clarification' }>; onSubmit: (answers: string[]) => void }) {
  const [picked, setPicked] = useState<string[]>(() => pause.questions.map(() => ''))
  const [typed, setTyped] = useState<string[]>(() => pause.questions.map(() => ''))
  const answers = pause.questions.map((q, i) => (picked[i] === OTHER || q.options.length === 0 ? typed[i].trim() : picked[i]))
  const set = (list: string[], i: number, v: string) => list.map((x, j) => (j === i ? v : x))

  return (
    <div className="card">
      <div className="section-title">A few questions before I search</div>
      <div className="section-sub" style={{ marginBottom: 16 }}>
        Round {pause.round}. Pick an answer or write your own. Unanswered questions are filled with a sensible default, which the brief records.
      </div>
      {pause.questions.map((q, i) => (
        <div className="qa" key={i}>
          <div className="qa-q">{q.question}</div>
          {q.why && <div className="qa-why">{q.why}</div>}
          {q.options.length > 0 && (
            <div className="chips">
              {[...q.options, OTHER].map((o) => (
                <button key={o} type="button" className={`choice ${picked[i] === o ? 'on' : ''}`} onClick={() => setPicked(set(picked, i, o))}>
                  {o}
                </button>
              ))}
            </div>
          )}
          {(picked[i] === OTHER || q.options.length === 0) && (
            <input className="input" style={{ marginTop: 10, maxWidth: 460 }} autoFocus placeholder="Type your answer" value={typed[i]} onChange={(e) => setTyped(set(typed, i, e.target.value))} />
          )}
        </div>
      ))}
      <div style={{ marginTop: 14 }}>
        <button className="btn primary" onClick={() => onSubmit(answers)}>
          Continue <ArrowRight size={16} />
        </button>
      </div>
    </div>
  )
}

export function PlanReview({ plan, onSubmit }: { plan: SearchPlan; onSubmit: (feedback: string) => void }) {
  const [feedback, setFeedback] = useState('')
  return (
    <div className="card">
      <div className="section-title">Review the search plan</div>
      <div className="section-sub" style={{ marginBottom: 18 }}>Nothing has been fetched yet. Approve it, or say what to change.</div>
      <dl className="kv">
        <dt>Titles</dt><dd>{plan.title_variants.join(', ')}</dd>
        <dt>Location</dt><dd>{plan.where}</dd>
        <dt>Ads from the last</dt><dd>{plan.max_days_old} days</dd>
        <dt>Match</dt><dd>{plan.title_only ? 'titles only' : 'titles and ad text'}</dd>
        <dt>Target</dt><dd>{plan.target_postings} unique postings</dd>
      </dl>
      {plan.rationale && <div className="note" style={{ marginTop: 14 }}>{plan.rationale}</div>}
      <textarea className="textarea" style={{ marginTop: 18 }} placeholder="e.g. add BI Analyst and look back 60 days" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      <div style={{ display: 'flex', gap: 10, marginTop: 12 }}>
        <button className="btn primary" onClick={() => onSubmit('')}><Check size={16} /> Approve and search</button>
        <button className="btn" disabled={!feedback.trim()} onClick={() => onSubmit(feedback.trim())}><Pencil size={15} /> Apply my changes</button>
      </div>
    </div>
  )
}

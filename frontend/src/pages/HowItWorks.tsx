import { useEffect, useState } from 'react'
import { api } from '../api'
import { Mermaid } from '../components/Mermaid'
import { PageHead, SectionHead } from '../components/ui'
import { useSettings } from '../settings'

const PRINCIPLES = [
  { t: 'The LLM reads, Python counts', d: 'The model judges relevance and extracts skills. Every number in the brief is computed in Python and cited as a numbered fact.' },
  { t: 'Two decisions in the graph', d: 'Is the request clear? If not, pause and ask. Are there enough postings? If not, broaden the search, at most twice.' },
  { t: 'Confidence by rule', d: 'High needs 30+ postings, or 20+ employer pay bands with a tight spread. Skills are capped at Medium because ads are cut to 500 characters.' },
  { t: 'Fact-checked prose', d: 'A number the model writes that is not in the facts is sent back once to fix, then removed. Each brief logs what was cut.' },
]

const NODES: [string, string][] = [
  ['intake', 'Parses the request with structured output and decides whether it is clear.'],
  ['clarify', 'interrupt() pauses with 1–3 questions; Command(resume=…) continues the same thread.'],
  ['plan_search', 'Title variants, location, date window and target, cleaned up in code.'],
  ['review_plan', 'Optional pause: approve or edit the plan before any ad is fetched.'],
  ['search_agent ⇄ run_tools', 'The model calls the Adzuna @tool within a call budget; duplicates are removed.'],
  ['check_coverage', 'Enough postings? Otherwise broaden (at most twice), then continue and say so.'],
  ['analyse_batch', 'Batches of 25 ads read in parallel with the Send API.'],
  ['merge_analysis', 'Merges skill spellings, then computes every statistic in Python.'],
  ['write_brief', 'Facts and outlook score in Python, prose by the LLM, assembled as a Pydantic brief.'],
]

export function HowItWorks() {
  const { theme } = useSettings()
  const [diagram, setDiagram] = useState<string | null>(null)
  useEffect(() => {
    api.graph().then((g) => setDiagram(g.mermaid)).catch(() => setDiagram(null))
  }, [])

  return (
    <>
      <PageHead eyebrow="Under the hood" title="How it works" sub="A LangGraph StateGraph with two human pauses, a tool-calling search loop and parallel analysis." />
      <div className="grid2">
        {PRINCIPLES.map((p, i) => (
          <div className="flow-step" key={p.t}>
            <div className="flow-num">{String(i + 1).padStart(2, '0')}</div>
            <div className="flow-title">{p.t}</div>
            <div className="flow-text">{p.d}</div>
          </div>
        ))}
      </div>
      <SectionHead title="The graph" sub="Dotted lines are conditional edges: each one is a routing decision." />
      <div className="card">{diagram ? <Mermaid code={diagram} theme={theme} /> : <div className="note">Loading…</div>}</div>
      <SectionHead title="The nodes" />
      <div className="card">
        {NODES.map(([n, d]) => (
          <div className="fact" key={n} style={{ gridTemplateColumns: '220px 1fr' }}>
            <span className="mono" style={{ color: 'var(--accent)' }}>{n}</span>
            <span>{d}</span>
          </div>
        ))}
      </div>
    </>
  )
}

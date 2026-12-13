import { LoaderCircle, Plus, RotateCcw, TriangleExclamationPoint } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { BriefView } from '../components/BriefView'
import { PlanReview, Progress, QuestionCard } from '../components/RunPanels'
import { Empty, PageHead } from '../components/ui'
import { useRun } from '../run'
import type { BriefDetail } from '../types'

const STATUS_LABEL = { idle: 'Idle', running: 'Working', paused: 'Waiting for you', done: 'Brief ready', error: 'Stopped' }

export function RunPage() {
  const run = useRun()
  const navigate = useNavigate()
  const [detail, setDetail] = useState<BriefDetail | null>(null)

  useEffect(() => {
    setDetail(null)
    if (run.status === 'done' && run.briefId) api.brief(run.briefId).then(setDetail).catch(() => setDetail(null))
  }, [run.status, run.briefId])

  if (run.status === 'idle') {
    return (
      <>
        <PageHead eyebrow="Market brief" title="No brief in progress" />
        <div className="card"><Empty title="Nothing running" sub="Start a brief from the home page." action={<button className="btn primary" onClick={() => navigate('/')}>New brief <Plus size={16} /></button>} /></div>
      </>
    )
  }

  return (
    <>
      <PageHead
        eyebrow="Market brief"
        title={detail ? `${detail.brief.role} · ${detail.brief.location}` : run.request}
        sub={detail ? `You asked: “${run.request}”` : 'Each step appears below as the agent works.'}
        right={
          <span className="status-badge">
            {run.status === 'running' && <LoaderCircle size={14} className="spin" />}
            {run.status !== 'running' && <span className="dot" style={{ background: run.status === 'done' ? 'var(--good)' : run.status === 'error' ? 'var(--bad)' : 'var(--warn)' }} />}
            {STATUS_LABEL[run.status]}
          </span>
        }
      />

      {run.status === 'paused' && run.pause?.kind === 'clarification' && (
        <div style={{ marginBottom: 14 }}><QuestionCard key={`${run.runId}-${run.pause.round}`} pause={run.pause} onSubmit={(answers) => run.resume({ answers })} /></div>
      )}
      {run.status === 'paused' && run.pause?.kind === 'plan_review' && (
        <div style={{ marginBottom: 14 }}><PlanReview plan={run.pause.plan} onSubmit={(feedback) => run.resume({ feedback })} /></div>
      )}
      {run.status === 'error' && (
        <div className="card error-card" style={{ marginBottom: 14 }}>
          <div className="card-label" style={{ color: 'var(--bad)' }}><TriangleExclamationPoint size={14} /> The run stopped</div>
          <div>{run.error}</div>
          <button className="btn" style={{ marginTop: 14 }} onClick={() => run.start(run.request)}><RotateCcw size={15} /> Try again</button>
        </div>
      )}

      {run.status === 'done' ? (
        <>
          {detail ? <BriefView detail={detail} /> : <div className="card note">Loading the brief…</div>}
          <details style={{ marginTop: 26 }}>
            <summary className="link" style={{ cursor: 'pointer' }}>What the agent did ({run.steps.length} steps)</summary>
            <div style={{ marginTop: 12 }}><Progress steps={run.steps} running={false} /></div>
          </details>
        </>
      ) : (
        <Progress steps={run.steps} running={run.status === 'running'} />
      )}
    </>
  )
}

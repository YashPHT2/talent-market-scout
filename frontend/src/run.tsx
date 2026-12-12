import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, streamEvents } from './api'
import { useSettings } from './settings'
import type { Pause, RunEvent } from './types'

export type RunStatus = 'idle' | 'running' | 'paused' | 'done' | 'error'

export interface Step { node: string; line: string }

export interface RunState {
  runId: string | null
  request: string
  status: RunStatus
  steps: Step[]
  pause: Pause | null
  briefId: string | null
  error: string | null
}

interface RunApi extends RunState {
  start: (request: string) => void
  resume: (value: { answers?: string[]; feedback?: string }) => void
  reset: () => void
}

const IDLE: RunState = { runId: null, request: '', status: 'idle', steps: [], pause: null, briefId: null, error: null }
const RunContext = createContext<RunApi | null>(null)
const RUN_KEY = 'talent-scout.run'
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

function applyEvent(state: RunState, event: RunEvent): RunState {
  switch (event.type) {
    case 'run':
      return { ...state, runId: event.run_id, request: event.request }
    case 'progress':
      return { ...state, steps: [...state.steps, { node: event.node, line: event.line }] }
    case 'pause':
      return { ...state, status: 'paused', pause: event.pause }
    case 'done':
      return { ...state, status: 'done', briefId: event.brief_id }
    case 'error':
      return { ...state, status: 'error', error: event.message }
  }
}

export function RunProvider({ children }: { children: ReactNode }) {
  const settings = useSettings()
  const [state, setState] = useState<RunState>(IDLE)
  const runIdRef = useRef<string | null>(null)

  const consume = useCallback(async (url: string, body: unknown) => {
    try {
      await streamEvents(url, body, (event) => {
        if (event.type === 'run') {
          runIdRef.current = event.run_id
          sessionStorage.setItem(RUN_KEY, event.run_id)
        }
        setState((s) => applyEvent(s, event))
      })
      setState((s) => (s.status === 'running' ? { ...s, status: 'error', error: 'The connection closed before the run finished.' } : s))
    } catch (err) {
      setState((s) => ({ ...s, status: 'error', error: err instanceof Error ? err.message : String(err) }))
    }
  }, [])

  useEffect(() => {
    const saved = sessionStorage.getItem(RUN_KEY)
    if (!saved) return
    let cancelled = false
    void (async () => {
      try {
        let snap = await api.run(saved)
        for (let i = 0; i < 5 && snap.status === 'running' && !cancelled; i++) {
          await wait(1200)
          snap = await api.run(saved)
        }
        if (cancelled) return
        runIdRef.current = snap.run_id
        const base = { runId: snap.run_id, request: snap.request, steps: snap.log, pause: snap.pause, briefId: snap.brief_id, error: snap.error }
        if (snap.status === 'stopped' || snap.status === 'running') {
          setState({ ...base, status: 'running', pause: null, error: null })
          void consume(`/api/runs/${snap.run_id}/resume`, {})
        } else {
          setState({ ...base, status: snap.status })
        }
      } catch {
        sessionStorage.removeItem(RUN_KEY)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [consume])

  const start = useCallback(
    (request: string) => {
      runIdRef.current = null
      setState({ ...IDLE, request, status: 'running' })
      void consume('/api/runs', { request, review_plan: settings.reviewPlan, user_id: settings.userId })
    },
    [consume, settings.reviewPlan, settings.userId],
  )

  const resume = useCallback(
    (value: { answers?: string[]; feedback?: string }) => {
      const runId = runIdRef.current
      if (!runId) return
      setState((s) => ({ ...s, status: 'running', pause: null, error: null }))
      void consume(`/api/runs/${runId}/resume`, value)
    },
    [consume],
  )

  const reset = useCallback(() => {
    runIdRef.current = null
    sessionStorage.removeItem(RUN_KEY)
    setState(IDLE)
  }, [])

  return <RunContext.Provider value={{ ...state, start, resume, reset }}>{children}</RunContext.Provider>
}

export function useRun(): RunApi {
  const value = useContext(RunContext)
  if (!value) throw new Error('useRun must be used inside RunProvider')
  return value
}

import type { AppConfig, BriefDetail, BriefSummary, Preferences, RunEvent, RunSnapshot } from './types'

async function errorText(response: Response): Promise<string> {
  try {
    const body = await response.json()
    if (typeof body?.detail === 'string') return body.detail
  } catch {
  }
  return `${response.status} ${response.statusText}`
}

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) throw new Error(await errorText(response))
  return response.json() as Promise<T>
}

export const api = {
  config: () => getJson<AppConfig>('/api/config'),
  briefs: () => getJson<BriefSummary[]>('/api/briefs'),
  brief: (id: string) => getJson<BriefDetail>(`/api/briefs/${id}`),
  fileUrl: (id: string, name: string) => `/api/briefs/${id}/files/${name}`,
  preferences: (user: string) => getJson<Preferences>(`/api/preferences?user_id=${encodeURIComponent(user)}`),
  forget: (user: string) => getJson<unknown>(`/api/preferences?user_id=${encodeURIComponent(user)}`, { method: 'DELETE' }),
  graph: () => getJson<{ mermaid: string }>('/api/graph'),
  run: (id: string) => getJson<RunSnapshot>(`/api/runs/${id}`),
}

export async function streamEvents(url: string, body: unknown, onEvent: (event: RunEvent) => void): Promise<void> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok || !response.body) throw new Error(await errorText(response))

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let newline: number
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (line) onEvent(JSON.parse(line) as RunEvent)
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as RunEvent)
}

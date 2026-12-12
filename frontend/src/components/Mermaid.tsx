import { useEffect, useRef, useState } from 'react'

export function Mermaid({ code, theme }: { code: string; theme: 'dark' | 'light' }) {
  const ref = useRef<HTMLDivElement>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const mermaid = (await import('mermaid')).default
        const dark = theme === 'dark'
        mermaid.initialize({
          startOnLoad: false,
          theme: 'base',
          fontFamily: 'Inter, sans-serif',
          flowchart: { curve: 'basis' },
          themeVariables: {
            primaryColor: dark ? '#16202b' : '#eef2f6',
            primaryBorderColor: dark ? '#2dd4bf' : '#0d9488',
            primaryTextColor: dark ? '#e6edf3' : '#0f1b26',
            lineColor: dark ? '#5c6c7c' : '#8d9cab',
            edgeLabelBackground: dark ? '#111821' : '#ffffff',
            tertiaryTextColor: dark ? '#8899aa' : '#566778',
            fontSize: '14px',
          },
        })
        const { svg } = await mermaid.render(`graph-${Date.now()}`, code)
        if (!cancelled && ref.current) ref.current.innerHTML = svg
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [code, theme])

  if (error) return <pre className="mono">{code}</pre>
  return <div ref={ref} className="mermaid-box" />
}

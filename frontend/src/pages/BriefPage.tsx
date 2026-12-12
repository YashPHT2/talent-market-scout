import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { BriefView } from '../components/BriefView'
import { Empty, PageHead } from '../components/ui'
import { shortDate } from '../format'
import type { BriefDetail } from '../types'

export function BriefPage() {
  const { root = '', name = '' } = useParams()
  const [detail, setDetail] = useState<BriefDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setDetail(null)
    setError(null)
    api.brief(`${root}/${name}`).then(setDetail).catch((e: Error) => setError(e.message))
  }, [root, name])

  const back = <Link to="/briefs" className="link" style={{ marginTop: 10 }}><ArrowLeft size={15} /> All briefs</Link>
  if (error) return <>{back}<div className="card" style={{ marginTop: 20 }}><Empty title="Brief not found" sub={error} /></div></>
  if (!detail) return <>{back}<div className="card note" style={{ marginTop: 20 }}>Loading…</div></>

  const b = detail.brief
  return (
    <>
      {back}
      <PageHead
        eyebrow={detail.source === 'sample' ? 'Submitted sample' : 'Market brief'}
        title={`${b.role} · ${b.location}`}
        sub={`${b.stats.relevant_postings} relevant postings · job ads from the last ${b.window_days} days · ${shortDate(b.run_notes.generated_at)}`}
      />
      <BriefView detail={detail} />
    </>
  )
}

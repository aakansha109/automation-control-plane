import { useEffect, useState } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type Report = { result: string; checks: { name: string; result: string }[]; started_at: string | null; finished_at: string | null; run_id?: string; error?: string }

export default function Operations({ api }: { api: Api }) {
  const [report, setReport] = useState<Report | null>(null)
  const [health, setHealth] = useState('Checking')
  const [error, setError] = useState('')
  async function refresh() {
    try {
      const [data, status] = await Promise.all([api<Report>('/api/validation'), api<{ status: string }>('/api/health')])
      setReport(data); setHealth(status.status); setError('')
    } catch (err) { setError((err as Error).message); setHealth('Unavailable') }
  }
  useEffect(() => { void refresh() }, [api])
  return <div><div className="heading-row"><div><p className="eyebrow">VERIFICATION</p><h1>Operations</h1><p className="muted">The latest Linux validation report. Scheduled checks continue when this tab closes.</p></div><button className="secondary" onClick={() => void refresh()}>Refresh checks</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    <section className="metrics"><div className="metric"><p>API and database</p><strong>{health}</strong><small>Checked on refresh</small></div><div className="metric"><p>Latest synthetic validation</p><strong>{report?.result.replaceAll('_', ' ') || 'Loading'}</strong><small>{report?.finished_at ? new Date(report.finished_at).toLocaleString() : 'No report yet'}</small></div><div className="metric"><p>Checks passed</p><strong>{report?.checks.filter(check => check.result === 'passed').length || 0}</strong><small>From the latest report</small></div></section>
    <section className="panel"><div className="panel-title"><div><h2>Executed checks</h2><p className="muted">A recorded result for each part of the synthetic workflow.</p></div></div><div className="details">{report?.checks.length ? report.checks.map(check => <div className="validation-row" key={check.name}><span>{check.name.replaceAll('_', ' ')}</span><span className={`status ${check.result === 'passed' ? 'completed' : 'failed'}`}>{check.result}</span></div>) : <p className="muted">The host has not written a validation report yet.</p>}{report?.error && <p className="error">{report.error}</p>}{report?.run_id && <p className="packet-meta">Validation run: {report.run_id}</p>}</div></section>
    <div className="guide-callout"><h2>What the report verifies</h2><p>HTTPS, React delivery, database, admin sign-in, team and integration endpoints, background processing, the content packet, MP4 integrity, approval, and audit. It does not certify visual browser behavior or account access that has not been authorized.</p></div>
  </div>
}

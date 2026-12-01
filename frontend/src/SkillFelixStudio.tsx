import { useEffect, useState } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type Pilot = { id: string; kind: string; state: string; created_at: string; result: Record<string, unknown> | null; error: string | null }

export default function SkillFelixStudio({ api, runs, canCreate, onOpen, onCreated }: { api: Api; runs: Pilot[]; canCreate: boolean; onOpen: (id: string) => void; onCreated: () => void }) {
  const [selected, setSelected] = useState<Pilot | null>(null)
  const [videoUrl, setVideoUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pilots = runs.filter(run => run.kind === 'skillfelix')

  useEffect(() => {
    if (!selected) return
    const fresh = runs.find(run => run.id === selected.id)
    if (fresh) setSelected(fresh)
  }, [runs, selected?.id])

  useEffect(() => {
    if (!selected?.result?.video) { setVideoUrl(''); return }
    let active = true
    let url = ''
    void (async () => {
      try {
        const token = sessionStorage.getItem('automation_token') || ''
        const response = await fetch(`/api/skillfelix/runs/${selected.id}/video`, { headers: { Authorization: `Bearer ${token}` } })
        if (!response.ok) throw new Error('Video preview unavailable')
        url = URL.createObjectURL(await response.blob())
        if (active) setVideoUrl(url)
      } catch (err) { if (active) setError((err as Error).message) }
    })()
    return () => { active = false; if (url) URL.revokeObjectURL(url) }
  }, [selected?.id, (selected?.result?.video as { sha256?: string } | undefined)?.sha256])

  async function startPilot() {
    setBusy(true); setError('')
    try {
      const run = await api<Pilot>('/api/runs', { method: 'POST', body: JSON.stringify({
        kind: 'skillfelix', account_id: 'skillfelix', data: {
          source_text: 'Setup time is before the clock edge; hold time is after the clock edge. Synthetic teaching sample only.',
          rights: 'synthetic_demo',
        },
      }) })
      setSelected(run); onCreated()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  const result = selected?.result
  const seo = result?.seo as { title: string; description: string; checks: string[] } | undefined
  const video = result?.video as { duration_seconds: number; sha256: string; bytes: number } | undefined
  return <div className="studio">
    <div className="heading-row"><div><p className="eyebrow">CONTENT STUDIO · SYNTHETIC PILOT</p><h1>SkillFelix</h1><p className="muted">Plan, render, review, and verify a VLSI teaching sample on the Linux worker.</p></div>{canCreate && <button className="primary" disabled={busy} onClick={() => void startPilot()}>{busy ? 'Starting…' : '＋ Run synthetic pilot'}</button>}</div>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="studio-note">This pilot uses generated teaching text. It does not ingest the real 500 GB library, inspect the live website, or publish to a platform.</div>
    <section className="studio-steps" aria-label="SkillFelix workflow">
      {['Library & rights', 'Article + social', 'Video render', 'SEO review', 'Owner approval'].map((step, index) => <div className="studio-step" key={step}><span>{String(index + 1).padStart(2, '0')}</span><strong>{step}</strong><small>{index === 0 ? 'Synthetic source only' : index === 2 ? 'FFmpeg MP4' : index === 4 ? 'Manual action only' : 'Draft for review'}</small></div>)}
    </section>
    <div className="studio-grid"><section className="panel"><div className="panel-title"><div><h2>Content runs</h2><p className="muted">Latest runs from the worker</p></div></div>
      {pilots.length === 0 ? <div className="empty"><div>▣</div><h3>No content run yet</h3><p>Start the synthetic pilot to test rendering and review.</p></div> : <div className="run-list">{pilots.map(run => <button className={selected?.id === run.id ? 'run-item selected' : 'run-item'} key={run.id} onClick={() => setSelected(run)}><span className="run-icon">▶</span><span className="run-copy"><strong>VLSI timing pilot</strong><small>{new Date(run.created_at).toLocaleString()}</small></span><span className={`status ${run.state}`}>{run.state.replaceAll('_', ' ')}</span></button>)}</div>}
    </section><section className="panel studio-detail"><div className="panel-title"><div><h2>Review packet</h2><p className="muted">Evidence, output, and approval</p></div></div>
      {!selected ? <div className="empty"><div>⌁</div><h3>Select a run</h3><p>Its article, SEO notes, and video will appear here.</p></div> : <div className="details">
        <div className="studio-packet-head"><strong>{selected.state.replaceAll('_', ' ')}</strong><button className="secondary" onClick={() => onOpen(selected.id)}>Open approval & audit →</button></div>
        {selected.error && <p className="error">{selected.error}</p>}
        {videoUrl && <video className="studio-video" controls preload="metadata" src={videoUrl} aria-label="Synthetic SkillFelix video" />}
        {video && <p className="packet-meta">Rendered MP4 · {video.duration_seconds}s · {(video.bytes / 1024).toFixed(0)} KB · SHA-256 {video.sha256.slice(0, 16)}…</p>}
        {result && <><h3>Article draft</h3><pre className="packet-copy">{String(result.article || '')}</pre><h3>Social draft</h3><p className="packet-copy">{String(result.social_copy || '')}</p>{seo && <><h3>SEO checklist</h3><p><b>{seo.title}</b><br />{seo.description}</p><ul>{seo.checks.map(check => <li key={check}>{check}</li>)}</ul></>}
          <p className="studio-note">Source evidence: synthetic app sample. Technical accuracy and rights must be confirmed for real material.</p></>}
      </div>}
    </section></div>
  </div>
}

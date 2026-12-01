import { useCallback, useEffect, useState, type FormEvent } from 'react'

type Api = <T>(path: string, options?: RequestInit) => Promise<T>
type Props = { api: Api }
type Watch = {
  id: string; label: string; url: string; terms: string; post_context: string;
  enabled: boolean; paid_consent: boolean; auto_draft: boolean; interval_hours: number;
  last_scanned_at: string | null; last_scan_status: string
}
type Item = {
  id: string; watch_id: string; watch_label: string; post_url: string; author: string;
  body: string; comment_url: string; score: number; category: string; reason: string;
  state: string; suggested_reply: string; source: string; created_at: string
}
type Status = {
  apify_connected: boolean; scheduler_running: boolean; scan_calls_24h: number;
  scan_call_cap_24h: number; posting_automated: boolean; data_notice: string
}
type Scan = { watch_id: string; status: string; found: number; new_items: number; auto_drafted: number; error: string; started_at: string }
const API = '/api/linkedin-lab/engagement'
const defaultTerms = 'VLSI, semiconductor, ASIC, RTL, STA, physical design, DFT, verification, agentic AI'

function formatTime(t: string | null): string { return t ? new Date(t).toLocaleString() : 'Not checked' }

export default function LinkedInEngagementMonitor({ api }: Props) {
  const [status, setStatus] = useState<Status | null>(null)
  const [watches, setWatches] = useState<Watch[]>([])
  const [items, setItems] = useState<Item[]>([])
  const [scans, setScans] = useState<Scan[]>([])
  const [filter, setFilter] = useState('open')
  const [label, setLabel] = useState('')
  const [url, setUrl] = useState('')
  const [context, setContext] = useState('')
  const [terms, setTerms] = useState(defaultTerms)
  const [interval, setInterval] = useState(12)
  const [enable, setEnable] = useState(false)
  const [consent, setConsent] = useState(false)
  const [autoDraft, setAutoDraft] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [paidOnce, setPaidOnce] = useState<Record<string, boolean>>({})
  const [resumeConsent, setResumeConsent] = useState<Record<string, boolean>>({})
  const [editing, setEditing] = useState<Record<string, string>>({})
  const [previewWatch, setPreviewWatch] = useState('')
  const [previewText, setPreviewText] = useState('')

  const refresh = useCallback(async () => {
    const [s, w, i, logs] = await Promise.all([
      api<Status>(`${API}/status`), api<Watch[]>(`${API}/watches`),
      api<Item[]>(`${API}/opportunities?state=${filter}`), api<Scan[]>(`${API}/scans`),
    ])
    setStatus(s); setWatches(w); setItems(i); setScans(logs)
    setEditing(old => {
      const next = { ...old }
      for (const row of i) if (!(row.id in next)) next[row.id] = row.suggested_reply
      return next
    })
  }, [api, filter])
  useEffect(() => { void refresh().catch(e => setError((e as Error).message)) }, [refresh])

  async function mutate<T>(path: string, method: string, body: object, success: (x: T) => string) {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<T>(path, { method, body: JSON.stringify(body) })
      setNotice(success(result))
      await refresh()
      return result
    } catch (e) { setError((e as Error).message || 'Request failed'); return null }
    finally { setBusy(false) }
  }

  async function addWatch(e: FormEvent) {
    e.preventDefault()
    const result = await mutate<Watch>(`${API}/watches`, 'POST', {
      url, label, post_context: context, terms, interval_hours: interval,
      enable_recurring_fetch: enable, consent_to_third_party_paid_fetch: consent,
      auto_draft: autoDraft,
    }, w => `Saved "${w.label}". ${w.enabled ? 'Recurring scans enabled.' : 'Not scheduled; testing mode.'}`)
    if (result) { setUrl(''); setLabel(''); setContext(''); setConsent(false); setEnable(false) }
  }

  async function runScan(w: Watch) {
    if (!paidOnce[w.id]) { setError('Check the one-time paid lookup authorization for this watch before scanning.'); return }
    const r = await mutate<{ status: string; found: number; new_items: number; auto_drafted: number; error: string }>(
      `${API}/watches/${w.id}/scan`, 'POST', { confirm_paid_fetch: true },
      x => `Scan ${x.status}. ${x.found} observed, ${x.new_items} new, ${x.auto_drafted} drafts. ${x.error || ''}`,
    )
    if (r) setPaidOnce(old => ({ ...old, [w.id]: false }))
  }

  async function importPreview() {
    if (!previewWatch) return
    const comments = previewText.split('\n').map(line => {
      const colon = line.indexOf(':')
      return colon >= 0 ? { author: line.slice(0, colon).trim(), text: line.slice(colon + 1).trim() }
        : { author: 'User supplied', text: line.trim() }
    }).filter(i => i.text).slice(0, 15)
    const result = await mutate<{ new_items: number }>(`${API}/watches/${previewWatch}/import-preview`, 'POST',
      { comments }, r => `Imported ${r.new_items} user-supplied items for dry-run scoring; NOT live LinkedIn data.`)
    if (result) setPreviewText('')
  }

  async function draftItem(row: Item) {
    await mutate<{ draft: string }>(`${API}/opportunities/${row.id}/draft`, 'POST', {},
      () => 'Claude prepared an editable public-comment reply. No comment was posted.')
  }
  async function markItem(row: Item, state: string) {
    await mutate<Item>(`${API}/opportunities/${row.id}`, 'PATCH',
      { state, suggested_reply: editing[row.id] ?? row.suggested_reply },
      () => `Saved review status: ${state}. No LinkedIn action was performed.`)
  }

  return <section style={{ marginTop: 20 }}>
    <h2>Public engagement monitor</h2>
    <p className="muted">Select public posts to track. The optional monitor checks for new comments, deduplicates them, highlights relevant conversations, and drafts replies for review. It never sends comments, invitations, or messages.</p>
    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', padding: 12, border: '1px solid #ddd', borderRadius: 10, marginBottom: 16 }}>
      <span><strong>Public-data provider:</strong> {status?.apify_connected ? 'Configured' : 'Not configured'}</span>
      <span><strong>Recurring worker:</strong> {status?.scheduler_running ? 'Running' : 'Not running'}</span>
      <span><strong>Actor calls:</strong> {status ? `${status.scan_calls_24h}/${status.scan_call_cap_24h} last 24h` : 'Loading'}</span>
      <button className="secondary" disabled={busy} onClick={() => void refresh().catch(e => setError((e as Error).message))}>Refresh</button>
    </div>
    <p className="muted" style={{ fontSize: 13 }}>Notice: Apify is a third-party public-data service that may charge for results and return incomplete comments. LinkedIn restricts unauthorized scraping; review its terms and your compliance requirements before enabling automated retrieval. The daily cap limits API calls, not necessarily billed rows. All external content is treated as untrusted data.</p>
    {error && <p role="alert" className="error">{error}</p>}
    {notice && <p role="status" className="notice">{notice}</p>}

    <details style={{ marginBottom: 22 }} open={watches.length === 0}>
      <summary style={{ cursor: 'pointer', fontWeight: 650, marginBottom: 12 }}>Add public post to watchlist</summary>
      <form onSubmit={e => void addWatch(e)}>
        <label>Label <input style={{ width: '100%' }} value={label} maxLength={120} onChange={e => setLabel(e.target.value)} placeholder="My AI/VLSI industry post" /></label>
        <label>Public LinkedIn post URL <input style={{ width: '100%' }} value={url} maxLength={1200} onChange={e => setUrl(e.target.value)} placeholder="https://www.linkedin.com/posts/..." /></label>
        <label>Post context (optional; use verified facts only) <textarea style={{ width: '100%' }} rows={2} value={context} onChange={e => setContext(e.target.value)} maxLength={3000} /></label>
        <label>Topics to prioritize (comma-separated) <textarea style={{ width: '100%' }} rows={2} value={terms} onChange={e => setTerms(e.target.value)} maxLength={700} /></label>
        <label style={{ display: 'block', marginBottom: 12 }}>Scan interval <select value={interval} onChange={e => setInterval(Number(e.target.value))}>
          <option value={6}>Every 6 hours</option><option value={12}>Every 12 hours</option><option value={24}>Every 24 hours</option>
        </select></label>
        <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={enable} onChange={e => setEnable(e.target.checked)} /> Enable recurring public-comment retrieval</label>
        <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={autoDraft} onChange={e => setAutoDraft(e.target.checked)} /> Draft up to 2 high-relevance replies per scan using Claude</label>
        {enable && <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> I authorize recurring third-party data calls and possible charges; I understand the LinkedIn policy risk</label>}
        <button className="primary" disabled={busy || label.trim().length < 3 || !url.startsWith('https://www.linkedin.com/') || (enable && (!consent || !status?.apify_connected))}>Save watched post</button>
      </form>
    </details>

    <h3>Watched public posts ({watches.length})</h3>
    {watches.length === 0 && <p className="muted">No posts yet. Add one to begin collecting real public engagement signals.</p>}
    {watches.map(w => <div key={w.id} style={{ border: '1px solid #ddd', borderRadius: 9, padding: 14, marginBottom: 12 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}><strong>{w.label}</strong><span>{w.enabled ? 'Recurring ON' : 'Paused'} · {w.interval_hours}h · last: {formatTime(w.last_scanned_at)} · {w.last_scan_status}</span></div>
      <a href={w.url} target="_blank" rel="noopener noreferrer">Open original public post</a>
      <div style={{ display: 'flex', gap: 10, marginTop: 10, flexWrap: 'wrap' }}>
        {!w.enabled && !w.paid_consent && <label style={{ alignSelf: 'center' }}><input type="checkbox" checked={Boolean(resumeConsent[w.id])} onChange={e => setResumeConsent(old => ({ ...old, [w.id]: e.target.checked }))} /> I authorize recurring third-party fetches and charges</label>}
        <button className="secondary" disabled={busy || (!w.enabled && (!status?.apify_connected || (!w.paid_consent && !resumeConsent[w.id])))} onClick={() => void mutate<Watch>(`${API}/watches/${w.id}`, 'PATCH', { enabled: !w.enabled, confirm_recurring_paid_fetch: !w.enabled && (w.paid_consent || Boolean(resumeConsent[w.id])) }, x => x.enabled ? 'Recurring scans enabled' : 'Recurring scans paused')}>{w.enabled ? 'Pause scans' : 'Resume scans'}</button>
        <label style={{ alignSelf: 'center' }}><input type="checkbox" checked={Boolean(paidOnce[w.id])} onChange={e => setPaidOnce(old => ({ ...old, [w.id]: e.target.checked }))} /> Authorize one potentially billed scan now</label>
        <button className="secondary" disabled={busy || !status?.apify_connected || !paidOnce[w.id]} onClick={() => void runScan(w)}>Scan public comments now</button>
      </div>
    </div>)}

    <details style={{ margin: '16px 0' }}>
      <summary style={{ cursor: 'pointer' }}>Test opportunity scoring without Apify (user-supplied examples)</summary>
      <p className="muted">Paste public comment excerpts, one per line, in the form <code>Author: comment</code>. These items are explicitly marked user-supplied, not live data.</p>
      <select aria-label="Choose watched post for preview" value={previewWatch} onChange={e => setPreviewWatch(e.target.value)}>
        <option value="">Choose a watched post</option>{watches.map(w => <option key={w.id} value={w.id}>{w.label}</option>)}
      </select>
      <textarea aria-label="User-supplied public comment examples" style={{ width: '100%', marginTop: 8 }} rows={4} maxLength={12000} value={previewText} onChange={e => setPreviewText(e.target.value)} placeholder="Engineer: How would you fix hold timing in an ASIC block?" />
      <button className="secondary" disabled={busy || !previewWatch || !previewText.trim()} onClick={() => void importPreview()}>Score supplied examples</button>
    </details>

    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
      <h3>Review queue ({items.length})</h3>
      <label>Filter <select aria-label="Opportunity status filter" value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="open">Needs attention</option><option value="all">All</option><option value="drafted">Drafts</option>
        <option value="reviewed">Reviewed</option><option value="dismissed">Dismissed</option><option value="replied_manually">Replied manually</option>
      </select></label>
    </div>
    {items.length === 0 && <p className="muted">No new opportunities yet. Add a watched post and run a scan, or test with supplied examples.</p>}
    {[...items].sort((a, b) => b.score - a.score).map(row => <div key={row.id} style={{ border: '1px solid #ddd', borderRadius: 9, padding: 14, marginBottom: 12 }}>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <strong>{row.author} · {row.watch_label}</strong><span>Relevance {row.score}/100 · {row.category} · {row.state}</span>
      </div>
      <p style={{ whiteSpace: 'pre-wrap' }}>{row.body}</p>
      <p className="muted" style={{ fontSize: 12 }}>Why flagged: {row.reason}. Source: {row.source === 'third_party' ? 'Third-party public-data actor' : 'User-supplied text'}.</p>
      <a href={row.comment_url || row.post_url} target="_blank" rel="noopener noreferrer">Open discussion on LinkedIn</a>
      <div style={{ margin: '10px 0' }}>
        {row.suggested_reply ? <label>Editable suggested reply <textarea style={{ width: '100%' }} rows={3} maxLength={3000} value={editing[row.id] ?? row.suggested_reply} onChange={e => setEditing(old => ({ ...old, [row.id]: e.target.value }))} /></label> :
          <button className="secondary" disabled={busy} onClick={() => void draftItem(row)}>Generate contextual reply draft</button>}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className="secondary" disabled={busy} onClick={() => void markItem(row, 'reviewed')}>Mark reviewed</button>
        <button className="secondary" disabled={busy} onClick={() => void markItem(row, 'dismissed')}>Dismiss</button>
        <button className="secondary" disabled={busy} onClick={() => void markItem(row, 'replied_manually')}>I replied on LinkedIn</button>
      </div>
      <p className="muted" style={{ fontSize: 12 }}>No automatic LinkedIn comment posting. Copy the reviewed draft and send it manually on LinkedIn.</p>
    </div>)}

    <details style={{ marginTop: 15 }}>
      <summary>Recent scan history ({scans.length})</summary>
      {scans.map((s, i) => <p key={`${s.watch_id}-${s.started_at}-${i}`} className="muted" style={{ margin: '9px 0' }}>
        {formatTime(s.started_at)} · {s.status} · {s.found} observed / {s.new_items} new / {s.auto_drafted} drafted {s.error ? `· ${s.error}` : ''}
      </p>)}
    </details>
  </section>
}

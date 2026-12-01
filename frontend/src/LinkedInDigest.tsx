import { useCallback, useEffect, useState, type CSSProperties } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type DigestItem = {
  id: string; received_at: string; within_24h: boolean; sender: string; subject: string
  preview: string; conversation_url: string | null; context_status: string
  summary: string | null; draft: string | null; source: string
}
type ScanStats = {
  checked: number; matched_notifications: number; new_notifications: number
  duplicate_notifications: number; partial_scan: boolean; window_hours: number
}
type Status = {configured: boolean; mode: string; search_window_hours: number; per_scan_cap: number; sending_enabled: boolean}
const box: CSSProperties = { border: '1px solid var(--border, #d7dfe8)', borderRadius: 12, padding: 16, marginTop: 14 }
const small: CSSProperties = { fontSize: 13, lineHeight: 1.55 }
const base = '/api/linkedin-lab/digest'

export default function LinkedInDigest({ api }: { api: Api }) {
  const [status, setStatus] = useState<Status | null>(null)
  const [items, setItems] = useState<DigestItem[]>([])
  const [scanInfo, setScanInfo] = useState<ScanStats | null>(null)
  const [summary, setSummary] = useState('')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState('')
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [editable, setEditable] = useState<Record<string, string>>({})
  const [filter, setFilter] = useState<'24h' | '72h'>('24h')

  const refresh = useCallback(async () => {
    const [s, response] = await Promise.all([
      api<Status>(`${base}/status`),
      api<{ items: DigestItem[] }>(`${base}/items`),
    ])
    setStatus(s)
    setItems(response.items)
    setEditable(old => {
      const next = { ...old }
      for (const entry of response.items) if (!(entry.id in next) && entry.draft) next[entry.id] = entry.draft
      return next
    })
  }, [api])

  useEffect(() => {
    void refresh().catch(err => setError((err as Error).message))
  }, [refresh])

  async function scan() {
    setBusy(true); setError(''); setNote(''); setProgress('Reading Gmail notification emails…')
    try {
      const result = await api<ScanStats>(`${base}/scan`, { method: 'POST' })
      setScanInfo(result)
      await refresh()
      setNote(`Checked ${result.checked} Gmail emails, found ${result.matched_notifications} candidate LinkedIn message notifications, including ${result.new_notifications} new.`)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false); setProgress('') }
  }

  async function summarize() {
    if (!consent) { setError('Check the Claude consent box first.'); return }
    setBusy(true); setError(''); setProgress('Claude is summarizing notifications…')
    try {
      const result = await api<{ summary: string; count: number; partial_summary?: boolean }>(`${base}/summary`, {
        method: 'POST', body: JSON.stringify({ consent_to_claude: true }),
      })
      setSummary(result.summary)
      setNote(`${result.count} notification(s) included. ${result.partial_summary ? 'Summary limited to the newest 12.' : ''}`)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false); setProgress('') }
  }

  async function draftReply(item: DigestItem) {
    if (!consent) { setError('Check the Claude consent box first.'); return }
    setBusy(true); setError(''); setProgress(`Drafting a reply for ${item.subject}…`)
    try {
      const result = await api<{ draft: string }>(`${base}/items/${encodeURIComponent(item.id)}/draft`, {
        method: 'POST', body: JSON.stringify({ consent_to_claude: true }),
      })
      setEditable(old => ({ ...old, [item.id]: result.draft }))
      await refresh()
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false); setProgress('') }
  }

  async function draftAll() {
    if (!consent) { setError('Check the Claude consent box first.'); return }
    const pending = items.filter(i => i.within_24h && i.preview.trim() && !i.draft).slice(0, 8)
    if (!pending.length) { setNote('No undrafted notifications found in the past 24 hours.'); return }
    if (!window.confirm(`Generate ${pending.length} Claude reply drafts from LinkedIn notification emails? These may not contain full conversations and will not be sent.`)) return
    setBusy(true); setError(''); let succeeded = 0; let failed = 0
    try {
      for (const [index, item] of pending.entries()) {
        setProgress(`Generating reply ${index + 1} of ${pending.length}…`)
        try {
          const result = await api<{ draft: string }>(`${base}/items/${encodeURIComponent(item.id)}/draft`, {
            method: 'POST', body: JSON.stringify({ consent_to_claude: true }),
          })
          setEditable(old => ({ ...old, [item.id]: result.draft }))
          succeeded++
        } catch { failed++ }
      }
      await refresh()
      setNote(`${succeeded} reply drafts created; ${failed} failed. Nothing sent to LinkedIn.`)
    } finally { setBusy(false); setProgress('') }
  }

  const visible = items.filter(item => filter === '72h' || item.within_24h)
  const shown = visible.slice(0, 100)

  return <div>
    <div className="heading-row"><div>
      <p className="eyebrow">LINKEDIN LAB · GMAIL NOTIFICATIONS</p>
      <h1>LinkedIn Message Digest</h1>
      <p className="muted">On-demand summaries and AI reply drafts based on actual LinkedIn notification emails.</p>
    </div></div>
    <div className="panel" style={{ padding: 18, marginTop: 12 }}>
      <p style={small}><b>Coverage:</b> LinkedIn email notifications only, <b>not a synchronized LinkedIn inbox</b>. Emails may be delayed, missing, or show only a preview. Nothing here sends a LinkedIn message.</p>
      <p style={small}>Gmail: <b>{status?.configured ? 'Encrypted test account available' : 'Not configured for lab'}</b> · Scan window: 72 hours · Latest inbox digest: 24 hours</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginTop: 12 }}>
        <button className="primary" disabled={busy || !status?.configured} onClick={() => void scan()}>{busy ? 'Working…' : 'Check Gmail notifications'}</button>
        <button className="secondary" disabled={busy} onClick={() => void refresh().catch(err => setError((err as Error).message))}>Refresh list</button>
        <button className="secondary" disabled={busy || !consent} onClick={() => void summarize()}>Summarize last 24 hours</button>
        <button className="secondary" disabled={busy || !consent} onClick={() => void draftAll()}>Draft up to 8 replies</button>
      </div>
      <label style={{ display: 'flex', alignItems: 'center', gap: 9, marginTop: 14, ...small }}>
        <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />
        I authorize sending the selected notification email text to Claude for summaries and reply drafts.
      </label>
      {progress && <p style={small} aria-live="polite">{progress}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {note && <p style={small}>{note}</p>}
      {scanInfo?.partial_scan && <p className="error">Partial scan: Gmail hit the 150-email safety cap. Older notifications may be missing.</p>}
      {scanInfo && <p style={small}>Last scan: {scanInfo.checked} checked · {scanInfo.new_notifications} new · {scanInfo.duplicate_notifications} previously recorded</p>}
    </div>
    {summary && <section className="panel" style={{ padding: 18, marginTop: 14 }}>
      <h2>Claude summary · Last 24 hours</h2>
      <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', lineHeight: 1.6, marginTop: 10 }}>{summary}</pre>
    </section>}
    <section style={{ ...box, marginTop: 18 }}>
      <h2>Message notification review</h2>
      <label style={{ display: 'flex', gap: 10, marginTop: 10, alignItems: 'center', ...small }}>
        Display received notifications
        <select value={filter} onChange={e => setFilter(e.target.value as '24h' | '72h')}>
          <option value="24h">Last 24 hours</option><option value="72h">Last 72 hours</option>
        </select>
      </label>
      {!shown.length && <p className="muted" style={{ marginTop: 12 }}>No matching notification emails have been scanned for this period.</p>}
      {shown.map(item => <article key={item.id} style={{ ...box, marginTop: 14 }}>
        <p className="eyebrow">RECEIVED {new Date(item.received_at).toLocaleString()} · EMAIL NOTIFICATION</p>
        <h3>{item.subject}</h3>
        <p style={small}><b>From:</b> {item.sender}</p>
        <p style={{ ...small, whiteSpace: 'pre-wrap', marginTop: 10 }}>{item.preview || '(No text content found in notification)'}</p>
        <p style={small}><b>Context:</b> notification email only — verify full conversation before sending</p>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
          <button className="secondary" disabled={busy || !consent || !item.preview.trim()} onClick={() => void draftReply(item)}>{item.draft ? 'Regenerate reply' : 'Generate AI reply'}</button>
          {item.conversation_url && <a href={item.conversation_url} target="_blank" rel="noopener noreferrer">Open LinkedIn conversation</a>}
          {!item.conversation_url && <a href="https://www.linkedin.com/messaging/" target="_blank" rel="noopener noreferrer">Open LinkedIn messages</a>}
        </div>
        {(editable[item.id] ?? item.draft) && <div style={{ marginTop: 12 }}>
          <label>Editable reply (not sent)
            <textarea rows={5} style={{ display: 'block', width: '100%', marginTop: 8 }} value={editable[item.id] ?? item.draft ?? ''} onChange={e => setEditable(old => ({ ...old, [item.id]: e.target.value }))} />
          </label>
          <button className="secondary" style={{ marginTop: 8 }} onClick={() => void navigator.clipboard.writeText(editable[item.id] ?? item.draft ?? '').then(() => setNote('Draft copied. Open LinkedIn and verify the conversation before sending.')).catch(() => setError('Clipboard unavailable. Select and copy the draft manually.'))}>Copy draft</button>
        </div>}
      </article>)}
    </section>
  </div>
}

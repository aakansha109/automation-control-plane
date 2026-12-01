import { useCallback, useEffect, useState } from 'react'

type Props = { api: <T>(path: string, options?: RequestInit) => Promise<T> }
type Item = { run_id: string; draft: string; publish_status: string; post_urn: string | null }
type Identity = { connected: boolean; name?: string; message?: string; posting_verified?: boolean }

export default function LinkedInPublisher({ api }: Props) {
  const [identity, setIdentity] = useState<Identity | null>(null)
  const [items, setItems] = useState<Item[]>([])
  const [selected, setSelected] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const refresh = useCallback(async () => {
    const [s, e] = await Promise.all([
      api<Identity>('/api/linkedin-lab/publisher/status'),
      api<{ items: Item[] }>('/api/linkedin-lab/publisher/eligible'),
    ])
    setIdentity(s); setItems(e.items)
  }, [api])
  useEffect(() => { void refresh().catch(e => setError(String(e))) }, [refresh])
  const item = items.find(x => x.run_id === selected)
  async function publish() {
    if (!item || !confirm || item.publish_status !== 'not_published') return
    setBusy(true); setError(''); setMessage('')
    try {
      const result = await api<{status: string; post_urn: string}>('/api/linkedin-lab/publisher/publish', {
        method: 'POST', body: JSON.stringify({run_id: item.run_id, confirm_publish: true}),
      })
      setMessage(`LinkedIn confirmed publishing: ${result.post_urn}`)
      setConfirm(false)
      await refresh()
    } catch (e) {
      setError((e as Error).message || 'Unable to confirm LinkedIn publishing. Check your account before trying again.')
      setConfirm(false)
      await refresh().catch(() => {})
    } finally { setBusy(false) }
  }
  return <div className="panel" style={{padding:24, maxWidth:900}}>
    <p className="eyebrow">EXPERIMENTAL LINKEDIN LAB</p>
    <h1>LinkedIn Publisher</h1>
    <p className="muted">Official API publishing from a previously approved LinkedIn draft. No automatic invitations or messages.</p>
    <p><strong>Account:</strong> {identity?.connected ? identity.name : 'Not connected in Lab API'}</p>
    {identity?.connected && <p className="muted">Sign-in verified. Posting is verified only after LinkedIn returns a post ID.</p>}
    <button className="secondary" disabled={busy} onClick={() => void refresh().catch(e => setError(String(e)))}>Refresh connection and drafts</button>
    <h2>Approved LinkedIn drafts</h2>
    {items.length === 0 ? <p className="muted">No approved LinkedIn drafts. Create and approve a LinkedIn workflow first.</p> :
    <select value={selected} onChange={e => {setSelected(e.target.value);setConfirm(false)}} style={{width:'100%',padding:10}}>
      <option value="">Choose an approved workflow</option>
      {items.map(x => <option key={x.run_id} value={x.run_id}>{x.run_id.slice(0,8)} — {x.publish_status} — {x.draft.slice(0,65)}</option>)}
    </select>}
    {item && <section style={{marginTop:16}}>
      <label>Approved content (read-only)</label>
      <textarea rows={9} readOnly value={item.draft} style={{width:'100%'}} />
      <p><strong>Publishing status:</strong> {item.publish_status}</p>
      {item.post_urn && <p>LinkedIn post ID: {item.post_urn}</p>}
      {item.publish_status === 'not_published' && <>
        <label style={{display:'block',margin:'12px 0'}}><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)}/> I reviewed this content and authorize publishing it publicly to my connected test LinkedIn account.</label>
        <button className="primary" disabled={!identity?.connected || !confirm || busy} onClick={() => void publish()}>{busy ? 'Publishing…' : 'Publish approved post via LinkedIn API'}</button>
      </>}
    </section>}
    {message && <p role="status" style={{color:'green'}}>{message}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    <p className="muted">If a request times out, check the LinkedIn account before creating a new workflow. A workflow cannot be published twice from this tab.</p>
  </div>
}

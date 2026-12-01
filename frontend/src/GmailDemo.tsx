import { useState } from 'react'

type Message = { id: string; from?: string; subject?: string; date?: string }
type Props = { api: <T,>(path: string, options?: RequestInit) => Promise<T>; onOpen: (id: string) => void }
export default function GmailDemo({ api, onOpen }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [connected, setConnected] = useState<boolean | null>(null)
  const [selected, setSelected] = useState('')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  async function refresh() {
    setBusy(true); setError(''); setInfo('')
    try {
      const status = await api<{connected: boolean}>('/api/gmail-demo/status')
      setConnected(status.connected)
      if (status.connected) {
        const result = await api<{messages: Message[]}>('/api/gmail-demo/messages')
        setMessages(result.messages)
      }
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function queue() {
    if (!selected || !consent) return
    setBusy(true); setError('')
    try {
      const result = await api<{run_id: string}>('/api/gmail-demo/queue', { method: 'POST', body: JSON.stringify({ message_id: selected, consent_to_claude: consent }) })
      setInfo('Email queued for Claude; open the workflow to review and approve. No email was sent yet.')
      onOpen(result.run_id)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <section className="gmail-demo">
    <div className="heading-row"><div><p className="eyebrow">CONNECTED TEST ACCOUNT</p><h1>Gmail inbox</h1><p className="muted">Five latest inbox messages · Gmail read + approved send · Admin only</p></div><button className="primary" disabled={busy} onClick={() => void refresh()}>{busy ? 'Loading…' : 'Refresh inbox'}</button></div>
    {error && <p role="alert" className="error">{error}</p>}
    {info && <p className="notice">{info}</p>}
    {connected === false && <p className="notice">Gmail not connected. Complete the local OAuth bootstrap described in the deployment guide.</p>}
    <div className="panel" style={{padding:20}}>
      {messages.length === 0 ? <p className="muted">Select Refresh inbox to load messages.</p> : messages.map(m => <label className="gmail-message" key={m.id}>
        <input type="radio" name="gmail-message" checked={selected === m.id} onChange={() => {setSelected(m.id);setConsent(false)}} />
        <span><strong>{m.subject || '(no subject)'}</strong><small>{m.from || 'Unknown sender'} · {m.date || ''}</small></span>
      </label>)}
      {selected && <div className="gmail-actions"><label className="inline-check"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />I approve sending this selected test email's plain-text body to Claude for drafting and storing it in the workflow history.</label><button className="primary" disabled={!consent || busy} onClick={() => void queue()}>Generate AI reply →</button></div>}
    </div>
    <p className="muted" style={{marginTop:16}}>This demo sends a reply only after workflow approval and an additional explicit Send via Gmail confirmation on the Overview page. It never deletes or marks inbox emails as read.</p>
  </section>
}

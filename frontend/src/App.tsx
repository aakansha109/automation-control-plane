import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import SkillFelixStudio from './SkillFelixStudio'
import TeamSettings from './TeamSettings'
import Integrations from './Integrations'
import GmailDemo from './GmailDemo'
import Operations from './Operations'
import LinkedInNetworking from './LinkedInNetworking'
import LinkedInPublisher from './LinkedInPublisher'
import LinkedInDigest from './LinkedInDigest'
import LinkedInAssistant from './LinkedInAssistant'
import LinkedInContentStudio from './LinkedInContentStudio'

type Kind = 'email' | 'linkedin' | 'recruitment' | 'candidate_outreach' | 'skillfelix'
type State = 'queued' | 'running' | 'pending_approval' | 'completed' | 'rejected' | 'failed'
type Run = {
  id: string; kind: Kind; account_id: string; state: State; stage: string;
  request: Record<string, string>; result: Record<string, unknown> | null; error: string | null;
  approval: { status: string; note: string | null } | null; created_at: string;
  audit?: { event: string; actor: string; created_at: string }[]
}
type Me = { username: string; role: 'admin' | 'hr'; permissions: string[] }

const definitions: Record<Kind, { label: string; icon: string; description: string; fields: { key: string; label: string; multiline?: boolean; hint?: string }[] }> = {
  email: { label: 'Email triage', icon: '✉', description: 'Classify a message and prepare a reviewable reply.', fields: [
    { key: 'from_address', label: 'From address', hint: 'sender@example.com' },
    { key: 'subject', label: 'Subject', hint: 'Partnership request' },
    { key: 'body', label: 'Message body', multiline: true, hint: 'Paste the authorized message here' },
  ] },
  linkedin: { label: 'LinkedIn draft', icon: '↗', description: 'Create a post draft for manual publishing.', fields: [
    { key: 'topic', label: 'Post topic', multiline: true, hint: 'A specific professional topic' },
  ] },
  recruitment: { label: 'Resume review', icon: '◇', description: 'Compare a resume with job criteria for recruiter review.', fields: [
    { key: 'job_requirements', label: 'Job requirements', multiline: true, hint: 'Skills and experience relevant to the role' },
    { key: 'resume_text', label: 'Resume text', multiline: true, hint: 'Paste text with candidate consent' },
  ] },
  candidate_outreach: { label: 'Candidate outreach', icon: '⇄', description: 'Chain resume review and an interview email draft.', fields: [
    { key: 'candidate_name', label: 'Candidate name', hint: 'Alex' },
    { key: 'role', label: 'Role', hint: 'Software Engineer' },
    { key: 'job_requirements', label: 'Job requirements', multiline: true },
    { key: 'resume_text', label: 'Resume text', multiline: true },
  ] },
  skillfelix: { label: 'SkillFelix studio', icon: '▶', description: 'A synthetic VLSI content and video pilot.', fields: [] },
}

const kinds = (Object.keys(definitions) as Kind[]).filter(item => item !== 'skillfelix')

function time(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function statusLabel(state: State) {
  return ({ queued: 'Queued', running: 'Processing', pending_approval: 'Needs approval', completed: 'Ready for action', rejected: 'Rejected', failed: 'Failed' })[state]
}

function App() {
  const [token, setToken] = useState(sessionStorage.getItem('automation_token') || '')
  const activeToken = useRef(token)
  activeToken.current = token
  const [password, setPassword] = useState('')
  const [username, setUsername] = useState('admin')
  const [code, setCode] = useState('')
  const [runs, setRuns] = useState<Run[]>([])
  const [me, setMe] = useState<Me | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Run | null>(null)
  const [kind, setKind] = useState<Kind>('email')
  const [account, setAccount] = useState('default')
  const [form, setForm] = useState<Record<string, string>>({})
  const [draft, setDraft] = useState('')
  const initializedDraftRun = useRef('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [view, setView] = useState<'overview' | 'new' | 'skillfelix' | 'integrations' | 'operations' | 'team' | 'guide' | 'gmail' | 'linkedin_assistant' | 'linkedin_networking' | 'linkedin_publisher' | 'linkedin_digest' | 'linkedin_content'>('overview')

  const logout = useCallback(() => {
    activeToken.current = ''
    sessionStorage.removeItem('automation_token')
    setToken(''); setMe(null); setRuns([]); setSelected(null); setSelectedId(null); setDraft(''); setNote(''); setError(''); setView('overview')
    initializedDraftRun.current = ''
  }, [])

  const api = useCallback(async <T,>(path: string, options?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...options,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options?.headers },
    })
    if (response.status === 401 && path !== '/api/login') {
      if (activeToken.current === token) logout()
      throw new Error('Session expired. Sign in again.')
    }
    const body = await response.json()
    if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Request failed')
    return body as T
  }, [token, logout])

  const refresh = useCallback(async () => {
    if (!token) return
    try {
      const data = await api<Run[]>('/api/runs')
      if (activeToken.current !== token) return
      setRuns(data)
      if (selectedId) {
        const detail = await api<Run>(`/api/runs/${selectedId}`)
        if (activeToken.current !== token) return
        setSelected(detail)
        if (detail.result?.draft && initializedDraftRun.current !== detail.id) {
          setDraft(String(detail.result.draft))
          initializedDraftRun.current = detail.id
        }
      }
    } catch (err) { if (activeToken.current === token) setError((err as Error).message) }
  }, [api, selectedId, token])

  useEffect(() => {
    let cancelled = false
    if (token) void api<Me>('/api/me').then(value => { if (!cancelled && activeToken.current === token) setMe(value) }).catch(() => { if (!cancelled) setMe(null) })
    else setMe(null)
    return () => { cancelled = true }
  }, [api, token])

  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 3000); return () => clearInterval(timer) }, [refresh])

  async function login(event: FormEvent) {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const result = await api<{ token: string }>('/api/login', { method: 'POST', body: JSON.stringify({ username, password, code }) })
      sessionStorage.setItem('automation_token', result.token)
      setToken(result.token); setPassword(''); setCode('')
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function create(event: FormEvent) {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const run = await api<Run>('/api/runs', { method: 'POST', body: JSON.stringify({ kind, account_id: account, data: form }) })
      if (activeToken.current !== token) return
      setForm({}); setSelectedId(run.id); setSelected(run); initializedDraftRun.current = ''; setView('overview'); await refresh()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function decide(decision: 'approved' | 'rejected') {
    if (!selected) return
    setError(''); setBusy(true)
    try {
      await api(`/api/runs/${selected.id}/decision`, { method: 'POST', body: JSON.stringify({ decision, note, ...(selected.kind !== 'skillfelix' && selected.result?.draft && decision === 'approved' ? { edited_draft: draft } : {}) }) })
      setNote(''); await refresh()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function sendApprovedGmail() {
    if (!selected || selected.kind !== 'email' || selected.state !== 'completed') return
    const recipient = selected.request.from_address || '(unknown)'
    const subject = selected.request.subject || '(no subject)'
    if (!window.confirm(`Send this approved reply through the connected TEST Gmail account?\n\nRecipient: ${recipient}\nSubject: Re: ${subject}\n\nThis actually sends an email. Continue?`)) return
    setError(''); setBusy(true)
    try {
      const result = await api<{status: string; to: string; gmail_message_id: string}>(`/api/gmail-demo/send/${selected.id}`, {
        method: 'POST', body: JSON.stringify({confirm_send: true})
      })
      await refresh()
      window.alert(`Gmail sent successfully to ${result.to}. Gmail message ID: ${result.gmail_message_id}`)
    } catch (err) { setError((err as Error).message); await refresh() }
    finally { setBusy(false) }
  }

  async function openRun(id: string) {
    setError(''); setSelectedId(id); setView('overview')
    try { const detail = await api<Run>(`/api/runs/${id}`); if (activeToken.current !== token) return; setSelected(detail); setDraft(String(detail.result?.draft || '')); initializedDraftRun.current = detail.result?.draft ? detail.id : '' }
    catch (err) { setError((err as Error).message) }
  }

  if (!token) return <main className="login-shell"><section className="login-card">
    <div className="brand-mark">◈</div><p className="eyebrow">AUTOMATION CONTROL PLANE</p>
    <h1>Welcome back.</h1><p className="muted">Sign in to review workflows and approve actions.</p>
    <form onSubmit={login}><label>Username<input value={username} onChange={e => setUsername(e.target.value)} required autoFocus /></label><label>Password<input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required /></label>
      <label>Authenticator code (when configured)<input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} maxLength={6} placeholder="6-digit code" /></label>
      {error && <p className="error" role="alert">{error}</p>}<button className="primary full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in →'}</button></form>
    <p className="login-foot">Self-hosted · Human approval required</p>
  </section></main>

  const isAdmin = me?.role === 'admin'
  const can = (permission: string) => isAdmin || Boolean(me?.permissions.includes(permission))
  const pending = runs.filter(run => run.state === 'pending_approval').length
  const active = runs.filter(run => run.state === 'queued' || run.state === 'running').length
  const ready = runs.filter(run => run.state === 'completed' && run.result?.gmail_send_status !== 'sent').length
  return <div className="shell">
    <aside className="sidebar">
      <div className="logo"><span className="logo-icon">◈</span><span>Control Plane<small>Multi-agent workspace</small></span></div>
      <p className="nav-label">WORKSPACE</p>
      <nav aria-label="Main navigation">
        <button className={view === 'overview' ? 'nav active' : 'nav'} onClick={() => setView('overview')}><span>▦</span> Overview</button>
        {can('workflows_create') && <button className={view === 'new' ? 'nav active' : 'nav'} onClick={() => setView('new')}><span>＋</span> New workflow</button>}
        {can('skillfelix_view') && <button className={view === 'skillfelix' ? 'nav active' : 'nav'} onClick={() => setView('skillfelix')}><span>▶</span> SkillFelix</button>}
        {can('integrations_view') && <button className={view === 'integrations' ? 'nav active' : 'nav'} onClick={() => setView('integrations')}><span>⌁</span> Integrations</button>}
        {isAdmin && <button className={view === 'linkedin_networking' ? 'nav active' : 'nav'} onClick={() => setView('linkedin_networking')}><span>◎</span> Networking Rules</button>}
        {isAdmin && <button className={view === 'linkedin_content' ? 'nav active' : 'nav'} onClick={() => setView('linkedin_content')}><span>✎</span> LinkedIn Content Studio</button>}
        {isAdmin && <button className={view === 'linkedin_publisher' ? 'nav active' : 'nav'} onClick={() => setView('linkedin_publisher')}><span>↗</span> LinkedIn Publisher</button>}
        {isAdmin && <button className={view === 'linkedin_digest' ? 'nav active' : 'nav'} onClick={() => setView('linkedin_digest')}><span>✉</span> LinkedIn Message Digest</button>}
        {isAdmin && <button className={view === 'linkedin_assistant' ? 'nav active' : 'nav'} onClick={() => setView('linkedin_assistant')}><span>↗</span> LinkedIn Assistant</button>}
        {can('integrations_view') && <button className={view === 'operations' ? 'nav active' : 'nav'} onClick={() => setView('operations')}><span>✓</span> Operations</button>}
        {isAdmin && <button className={view === 'gmail' ? 'nav active' : 'nav'} onClick={() => setView('gmail')}><span>✉</span> Gmail inbox</button>}
        {isAdmin && <button className={view === 'team' ? 'nav active' : 'nav'} onClick={() => setView('team')}><span>♧</span> Team access</button>}
        <button className={view === 'guide' ? 'nav active' : 'nav'} onClick={() => setView('guide')}><span>⌘</span> Quick guide</button>
      </nav>
      <div className="sidebar-bottom"><span className="live-dot" /> Worker-backed queue<br /><small>Runs continue when this tab closes</small></div>
    </aside>
    <div className="content">
      <header className="topbar"><span>Workspace <span className="crumb">/ {({ overview: 'Overview', linkedin_networking: 'Networking Rules', linkedin_content: 'LinkedIn Content Studio', linkedin_publisher: 'LinkedIn Publisher', linkedin_digest: 'LinkedIn Message Digest', linkedin_assistant: 'LinkedIn Assistant', new: 'New workflow', skillfelix: 'SkillFelix', integrations: 'Integrations', operations: 'Operations', team: 'Team access', guide: 'Quick guide', gmail: 'Gmail inbox' })[view]}</span></span>
        <div className="top-actions"><span className="admin-badge">{me ? `${me.username} · ${me.role.toUpperCase()}` : 'Loading'}</span><button className="text-button" onClick={logout}>Sign out</button></div></header>
      <main className="main">
        {error && <div className="error banner" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
        {view === 'overview' && <>
          <div className="heading-row"><div><p className="eyebrow">LIVE OPERATIONS</p><h1>Overview</h1><p className="muted">Track every agent run and review work before action.</p></div>{can('workflows_create') && <button className="primary" onClick={() => setView('new')}>＋ New workflow</button>}</div>
          <section className="metrics" aria-label="Workflow summary">
            <div className="metric"><span className="metric-icon amber">◎</span><p>Needs approval</p><strong>{pending}</strong><small>Human decision pending</small></div>
            <div className="metric"><span className="metric-icon blue">↻</span><p>In progress</p><strong>{active}</strong><small>Queued or processing</small></div>
            <div className="metric"><span className="metric-icon green">✓</span><p>Ready for action</p><strong>{ready}</strong><small>Approved drafts</small></div>
            <div className="metric"><span className="metric-icon purple">▤</span><p>Total runs</p><strong>{runs.length}</strong><small>Most recent 100</small></div>
          </section>
          <div className="workspace-grid">
            <section className="panel list-panel"><div className="panel-title"><div><h2>Recent workflows</h2><p className="muted">Select a run to inspect its result and audit trail.</p></div><span className="count">{runs.length}</span></div>
              {runs.length === 0 ? <div className="empty"><div>◇</div><h3>No workflows yet</h3><p>Start with an email, post, or resume review.</p>{can('workflows_create') && <button className="secondary" onClick={() => setView('new')}>Create first workflow</button>}</div> :
                <div className="run-list">{runs.map(run => <button key={run.id} className={selectedId === run.id ? 'run-item selected' : 'run-item'} onClick={() => void openRun(run.id)}>
                  <span className="run-icon">{definitions[run.kind]?.icon || '◇'}</span><span className="run-copy"><strong>{definitions[run.kind]?.label || run.kind}</strong><small>{run.account_id} · {time(run.created_at)}</small></span><span className={`status ${run.state}`}>{run.result?.gmail_send_status === 'sent' ? 'Email sent' : statusLabel(run.state)}</span>
                </button>)}</div>}
            </section>
            <section className="panel detail-panel"><div className="panel-title"><div><h2>Run details</h2><p className="muted">Decision and audit record</p></div></div>
              {!selected ? <div className="empty detail-empty"><div>⌁</div><h3>Select a workflow</h3><p>Details appear here as soon as a run is selected.</p></div> : <div className="details">
                <div className="detail-header"><div><p className="eyebrow">{selected.id.slice(0, 8)}</p><h3>{definitions[selected.kind]?.label || selected.kind}</h3></div><span className={`status ${selected.state}`}>{selected.result?.gmail_send_status === 'sent' ? 'Email sent' : statusLabel(selected.state)}</span></div>
                <dl className="facts"><div><dt>Account</dt><dd>{selected.account_id}</dd></div><div><dt>Created</dt><dd>{time(selected.created_at)}</dd></div></dl>
                <details className="source"><summary>Source material</summary>{Object.entries(selected.request).map(([key, value]) => <div key={key}><strong>{key.replaceAll('_', ' ')}</strong><p>{value}</p></div>)}</details>
                {selected.error && <p className="error">{selected.error}</p>}
                {selected.result && <div className="result"><h4>Agent output</h4><p><b>Prepared by:</b> {String(selected.result.agent || '')}</p><p>{String(selected.result.summary || '')}</p>
                  {Boolean(selected.result.priority) && <p><b>Priority:</b> {String(selected.result.priority)}</p>}
                  {typeof selected.result.score === 'number' && <div className="score"><strong>{selected.result.score}%</strong><span>keyword evidence match</span></div>}
                  {Array.isArray(selected.result.matched_terms) && <p><b>Matched:</b> {selected.result.matched_terms.join(', ') || 'None'}</p>}
                  {Array.isArray(selected.result.missing_terms) && <p><b>Not found:</b> {selected.result.missing_terms.join(', ') || 'None'}</p>}
                  {Boolean(selected.result.disclaimer) && <p className="notice">{String(selected.result.disclaimer)}</p>}
                  {Boolean(selected.result.draft) && <label className="draft-label">Draft<textarea value={draft} onChange={e => setDraft(e.target.value)} readOnly={selected.state !== 'pending_approval' || selected.kind === 'skillfelix'} rows={7} /></label>}
                  <p className="next-action">{String(selected.result.next_action || '')}</p>
                </div>}
                {selected.state === 'pending_approval' && can(selected.kind === 'skillfelix' ? 'skillfelix_approve' : 'workflows_approve') && <div className="decision-box"><h4>Approval required</h4><p>Review the source and output before deciding. Approval prepares a manual action; it does not send or publish.</p>
                  <textarea placeholder="Decision note (optional)" value={note} onChange={e => setNote(e.target.value)} rows={2} /><div className="decision-actions"><button className="secondary" disabled={busy} onClick={() => void decide('rejected')}>Reject</button><button className="primary" disabled={busy} onClick={() => void decide('approved')}>Approve draft</button></div></div>}
                {isAdmin && selected.kind === 'email' && (selected.account_id === 'gmail-demo' || selected.account_id.startsWith('gmail-demo:')) && selected.state === 'completed' && selected.approval?.status === 'approved' && <div className="decision-box">
                  <h4>Gmail delivery</h4>
                  {selected.result?.gmail_send_status === 'sent' ?
                    <p className="notice">Successfully sent through Gmail. Message ID: {String(selected.result.gmail_sent_message_id || '')}</p> :
                   selected.result?.gmail_send_status ?
                    <p className="notice">Send state: {String(selected.result.gmail_send_status)}. Check the Gmail Sent folder; automatic retries are disabled.</p> :
                    <><p>Approved draft is ready. Recipient: <b>{selected.request.from_address}</b>. Sending requires a separate confirmation and uses your connected test Gmail account.</p>
                      <button className="primary" disabled={busy} onClick={() => void sendApprovedGmail()}>{busy ? 'Sending…' : 'Send via Gmail →'}</button>
                    </>}
                </div>}
                <div className="audit"><h4>Audit trail</h4>{selected.audit?.map((item, index) => <div className="audit-item" key={index}><span className="audit-dot" /><div><strong>{item.event.replaceAll('_', ' ')}</strong><small>{item.actor} · {time(item.created_at)}</small></div></div>)}</div>
              </div>}
            </section>
          </div>
        </>}
        {view === 'skillfelix' && can('skillfelix_view') && <SkillFelixStudio api={api} runs={runs} canCreate={can('skillfelix_create')} onOpen={id => void openRun(id)} onCreated={() => void refresh()} />}
        {view === 'gmail' && isAdmin && <GmailDemo api={api} onOpen={id => void openRun(id)} />}
        {view === 'linkedin_assistant' && isAdmin && <LinkedInAssistant api={api} />}
        {view === 'linkedin_networking' && isAdmin && <LinkedInNetworking api={api} />}
        {view === 'linkedin_content' && isAdmin && <LinkedInContentStudio api={api} onOpenRun={id => void openRun(id)} onPublisher={() => setView('linkedin_publisher')} />}
        {view === 'linkedin_publisher' && isAdmin && <LinkedInPublisher api={api} />}
        {view === 'linkedin_digest' && isAdmin && <LinkedInDigest api={api} />}
        {view === 'integrations' && can('integrations_view') && <Integrations api={api} admin={isAdmin} canResearch={can('research_use')} />}
        {view === 'operations' && can('integrations_view') && <Operations api={api} />}
        {view === 'team' && isAdmin && <TeamSettings api={api} />}
        {view === 'new' && can('workflows_create') && <div className="new-layout"><div className="heading-row"><div><p className="eyebrow">START A WORKFLOW</p><h1>New workflow</h1><p className="muted">Choose an agent lane and provide the authorized source material.</p></div></div>
          <div className="new-grid"><div className="kind-list">{kinds.map(item => <button key={item} className={kind === item ? 'kind-card chosen' : 'kind-card'} onClick={() => { setKind(item); setForm({}) }}><span className="kind-icon">{definitions[item].icon}</span><span><strong>{definitions[item].label}</strong><small>{definitions[item].description}</small></span></button>)}</div>
          <form className="panel workflow-form" onSubmit={create}><div className="form-top"><span className="run-icon">{definitions[kind].icon}</span><div><h2>{definitions[kind].label}</h2><p className="muted">{definitions[kind].description}</p></div></div>
            <label>Account or workspace ID<input value={account} onChange={e => setAccount(e.target.value)} maxLength={80} required /></label>
            {definitions[kind].fields.map(field => <label key={field.key}>{field.label}{field.multiline ? <textarea rows={field.key === 'resume_text' || field.key === 'body' ? 6 : 3} placeholder={field.hint} value={form[field.key] || ''} onChange={e => setForm({ ...form, [field.key]: e.target.value })} required maxLength={20000} /> : <input placeholder={field.hint} value={form[field.key] || ''} onChange={e => setForm({ ...form, [field.key]: e.target.value })} required maxLength={20000} />}</label>)}
            <div className="form-foot"><p>◈ Every run pauses for human approval.</p><button className="primary" disabled={busy}>{busy ? 'Starting…' : 'Start workflow →'}</button></div>
          </form></div></div>}
        {view === 'guide' && <div className="guide"><p className="eyebrow">HOW IT WORKS</p><h1>Quick guide</h1><p className="muted">A safe path from source material to a reviewed action.</p>
          <div className="guide-grid"><article><span>01</span><h2>Start a workflow</h2><p>Choose a lane and enter material you are authorized to process. Account IDs keep the source of each run visible.</p></article><article><span>02</span><h2>Review the result</h2><p>A background worker prepares a draft or keyword evidence. The run waits in the approval queue.</p></article><article><span>03</span><h2>Approve or reject</h2><p>Edit a draft, add a decision note, and approve. The system records your choice and prepares a manual action.</p></article></div>
          <div className="guide-callout"><h2>Before connecting providers</h2><p>Configure official APIs, account-scoped OAuth, MFA, and retention rules. LinkedIn and hiring actions require permission and human review.</p></div>
        </div>}
      </main>
    </div>
  </div>
}

export default App

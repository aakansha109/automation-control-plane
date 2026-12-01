import { useEffect, useState } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type Provider = { id: string; name: string; model: string; docs: string; connected: boolean; mode: string }
type Repo = { repo: string; sha?: string; date?: string; status: string }
type Host = { checked_at: string | null; codex: { version: string | null; account_connected: boolean }; claude: { version: string | null; account_connected: boolean }; agent_reach: { version: string | null }; rea: { version: string | null } }
type Research = { id: string; state: string; items?: { title: string; url: string; text: string }[]; error?: string }

export default function Integrations({ api, admin, canResearch = false }: { api: Api; admin: boolean; canResearch?: boolean }) {
  const [providers, setProviders] = useState<Provider[]>([])
  const [repos, setRepos] = useState<Repo[]>([])
  const [host, setHost] = useState<Host | null>(null)
  const [keys, setKeys] = useState<Record<string, string>>({})
  const [prompt, setPrompt] = useState('Explain one way to verify a VLSI teaching claim against the provided source.')
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [query, setQuery] = useState('FastAPI React FFmpeg content pipeline')
  const [research, setResearch] = useState<Research | null>(null)
  const reload = () => void api<Provider[]>('/api/integrations').then(setProviders).catch(err => setError(err.message))
  useEffect(() => { reload(); void api<Host>('/api/integrations/host').then(setHost).catch(() => setHost(null)) }, [api])
  useEffect(() => {
    if (!research || research.state !== 'queued') return
    const timer = window.setInterval(() => void api<Research>(`/api/research/${research.id}`).then(setResearch).catch(err => setError(err.message)), 2000)
    return () => clearInterval(timer)
  }, [api, research?.id, research?.state])
  async function startResearch() {
    setBusy(true); setError('')
    try { setResearch(await api<Research>('/api/research', { method: 'POST', body: JSON.stringify({ query }) })) }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  async function checkRepos() { setError(''); try { setRepos(await api<Repo[]>('/api/integrations/repos')) } catch (err) { setError((err as Error).message) } }
  async function connect(id: string) {
    setBusy(true); setError('')
    try { await api(`/api/integrations/${id}`, { method: 'POST', body: JSON.stringify({ api_key: keys[id] }) }); setKeys({ ...keys, [id]: '' }); reload() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  async function disconnect(id: string) {
    setBusy(true); setError('')
    try { await api(`/api/integrations/${id}`, { method: 'DELETE' }); reload() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  async function ask(id: string) {
    setBusy(true); setError(''); setAnswer('')
    try { const data = await api<{ answer: string; model: string }>(`/api/integrations/${id}/ask`, { method: 'POST', body: JSON.stringify({ prompt }) }); setAnswer(`${data.model}\n\n${data.answer}`) }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  return <div className="integrations"><div className="heading-row"><div><p className="eyebrow">RESEARCH & AI</p><h1>Integrations</h1><p className="muted">Check source repositories and connect API billed model access.</p></div><button className="secondary" onClick={() => void checkRepos()}>Check GitHub versions</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="studio-note">Claude Code and Codex CLI subscription sign-in is separate from these API keys. This panel never asks for those account passwords or OAuth tokens. API connections are tested before saving.</div>
    <div className="integration-grid"><section className="panel workflow-form"><h2>Research tools</h2><p className="muted">Agent Reach reads public sources; REA inspects software. Both are tracked separately.</p>
      <div className="repo-list">{['Panniantong/Agent-Reach', 'morluto/rea'].map(name => { const repo = repos.find(item => item.repo === name); return <article key={name}><strong>{name.includes('Agent-Reach') ? 'Agent Reach' : 'REA'}</strong><a href={`https://github.com/${name}`} target="_blank" rel="noreferrer">View repository ↗</a><small>{repo ? repo.status === 'available' ? `Latest checked: ${repo.sha} · ${repo.date}` : 'GitHub unavailable' : 'Click Check GitHub versions'}</small></article> })}</div>
      <div className="host-status"><h3>Linux host tools</h3><p>Agent Reach: {host?.agent_reach.version || 'not installed'} · REA: {host?.rea.version || 'not installed'}</p><p>Codex CLI: {host?.codex.version || 'not installed'} · {host?.codex.account_connected ? 'account connected' : 'sign-in needed'}</p><p>Claude Code: {host?.claude.version || 'not installed'} · {host?.claude.account_connected ? 'account connected' : 'sign-in needed'}</p><small>Checked {host?.checked_at ? new Date(host.checked_at).toLocaleString() : 'not yet'}</small></div>
      {canResearch && <div className="research-box"><h3>Search GitHub with Agent Reach</h3><label>Research query<input value={query} onChange={e => setQuery(e.target.value)} maxLength={300} /></label><button className="primary" disabled={busy || research?.state === 'queued' || !query.trim()} onClick={() => void startResearch()}>Search public sources</button>{research && <p className="muted">Research {research.state === 'queued' ? 'queued on Linux; results usually arrive within a minute' : research.state}</p>}{research?.error && <p className="error">{research.error}</p>}{research?.items?.map(item => <article className="research-result" key={item.url}>{item.url.startsWith('https://github.com/') ? <a href={item.url} target="_blank" rel="noreferrer">{item.title} ↗</a> : <strong>{item.title}</strong>}<p>{item.text}</p></article>)}</div>}
      <p className="muted">Source discovery results require evidence review. REA is installed for software diagnostics and requires an authorized analysis target.</p></section>
      <section className="panel workflow-form"><h2>Model connections</h2><p className="muted">An admin can enter a provider API key here. The key is verified, encrypted on the server, and never returned to the browser.</p>
        {providers.map(provider => <div className="provider" key={provider.id}><div className="studio-packet-head"><strong>{provider.name}</strong><span className={`status ${provider.connected ? 'completed' : 'queued'}`}>{provider.connected ? 'Connected' : 'Not connected'}</span></div><p className="muted">{provider.model} · {provider.mode} · <a href={provider.docs} target="_blank" rel="noreferrer">Get API key ↗</a></p>
          {admin && !provider.connected && <div className="provider-connect"><input type="password" placeholder="Paste provider API key" autoComplete="off" value={keys[provider.id] || ''} onChange={e => setKeys({ ...keys, [provider.id]: e.target.value })} /><button className="primary" disabled={busy || !keys[provider.id]} onClick={() => void connect(provider.id)}>Connect</button></div>}
          {admin && provider.connected && <div className="provider-connect"><button className="secondary" disabled={busy} onClick={() => void ask(provider.id)}>Test with prompt</button><button className="text-button" disabled={busy} onClick={() => void disconnect(provider.id)}>Disconnect</button></div>}
        </div>)}
        {admin && providers.some(item => item.connected) && <label>Test prompt<textarea rows={3} maxLength={3000} value={prompt} onChange={e => setPrompt(e.target.value)} /></label>}
        {answer && <pre className="packet-copy">{answer}</pre>}
      </section></div>
      <div className="guide-callout"><h2>Connect CLI accounts on the Linux desktop</h2><p>Open a terminal in your VNC session as <code>appuser</code>. Run <code>codex login --device-auth</code> for Codex and <code>claude</code> for Claude Code, then complete each provider's own browser sign-in. The status above refreshes every 15 minutes. The browser dashboard does not handle subscription credentials or execute unrestricted shell commands.</p></div>
  </div>
}

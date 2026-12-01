import { useEffect, useState } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type User = { username: string; role: string; permissions: string[]; active: boolean; totp_secret?: string }
const choices = [
  ['workflows_view', 'View operations'], ['workflows_create', 'Start operations'], ['workflows_approve', 'Approve operations'],
  ['skillfelix_view', 'View SkillFelix'], ['skillfelix_create', 'Start SkillFelix'], ['skillfelix_approve', 'Approve SkillFelix'], ['integrations_view', 'View integrations'],
  ['research_use', 'Use public research'],
]

export default function TeamSettings({ api }: { api: Api }) {
  const [users, setUsers] = useState<User[]>([])
  const [username, setUsername] = useState('hr')
  const [password, setPassword] = useState('')
  const [permissions, setPermissions] = useState<string[]>(['workflows_view', 'workflows_create', 'skillfelix_view', 'skillfelix_create'])
  const [setup, setSetup] = useState<User | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const reload = () => void api<User[]>('/api/users').then(setUsers).catch(err => setError(err.message))
  useEffect(reload, [api])
  async function create() {
    setBusy(true); setError('')
    try {
      const user = await api<User>('/api/users', { method: 'POST', body: JSON.stringify({ username, password, permissions }) })
      setSetup(user); setPassword(''); reload()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  async function save(user: User) {
    setBusy(true); setError('')
    try { await api(`/api/users/${user.username}`, { method: 'PUT', body: JSON.stringify({ permissions: user.permissions, active: user.active }) }); reload() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  return <div className="team"><div className="heading-row"><div><p className="eyebrow">ACCESS CONTROL</p><h1>Team access</h1><p className="muted">Create an HR login and choose exactly which areas it can use.</p></div></div>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="team-grid"><section className="panel workflow-form"><h2>Create HR login</h2><p className="muted">HR signs in with a password and an authenticator code.</p><label>Username<input value={username} onChange={e => setUsername(e.target.value)} /></label><label>Temporary password<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={12} placeholder="At least 12 characters" /></label><div className="checks">{choices.map(([key, label]) => <label key={key}><input type="checkbox" checked={permissions.includes(key)} onChange={e => setPermissions(e.target.checked ? [...permissions, key] : permissions.filter(item => item !== key))} />{label}</label>)}</div><button className="primary" disabled={busy || password.length < 12} onClick={() => void create()}>Create HR login</button>
      {setup?.totp_secret && <div className="studio-note"><strong>Save this HR authenticator key now. It is shown only once:</strong><code>{setup.totp_secret}</code><p>Add it as a time-based code in an authenticator app, then sign in as {setup.username}.</p></div>}</section>
      <section className="panel"><div className="panel-title"><div><h2>Existing HR logins</h2><p className="muted">Saving permissions ends the user’s current session.</p></div></div>{users.length === 0 ? <div className="empty"><h3>No HR login yet</h3></div> : <div className="team-list">{users.map(user => <div className="team-user" key={user.username}><div className="studio-packet-head"><h3>{user.username}</h3><label className="inline-check"><input type="checkbox" checked={user.active} onChange={e => setUsers(users.map(item => item.username === user.username ? { ...item, active: e.target.checked } : item))} />Active</label></div><div className="checks">{choices.map(([key, label]) => <label key={key}><input type="checkbox" checked={user.permissions.includes(key)} onChange={e => setUsers(users.map(item => item.username === user.username ? { ...item, permissions: e.target.checked ? [...item.permissions, key] : item.permissions.filter(value => value !== key) } : item))} />{label}</label>)}</div><button className="secondary" disabled={busy} onClick={() => void save(user)}>Save access</button></div>)}</div>}</section></div>
  </div>
}

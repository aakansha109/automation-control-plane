import { useCallback, useEffect, useState, type CSSProperties } from 'react'
import LinkedInSelectedProfiles from './LinkedInSelectedProfiles'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type Rules = {
  enabled: boolean
  job_titles: string[]
  industries: string[]
  locations: string[]
  skills: string[]
  experience_min: number
  experience_max: number
  min_score: number
  propose_outgoing: boolean
  propose_incoming: boolean
}
type RulesResponse = { version: number; rules: Rules; updated_at?: string | null }
type Profile = { id: string; name: string; title: string; experience: number; location: string; industry: string; skills: string[]; direction: 'outgoing' | 'incoming'; profile_url?: string; source?: string }
type QueueItem = { id: string; candidate: Profile; direction: string; score: number; reasons: string[]; rules_version: number; status: string; decision_note?: string; created_at: string }
type ActivityItem = { id: number; event: string; actor: string; data: Record<string, string | number | boolean>; created_at: string }

const separated = (values: string[]) => values.join(', ')
const split = (text: string) => [...new Set(text.split(',').map(item => item.trim()).filter(Boolean))]
const formBox: CSSProperties = { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 14, marginTop: 12 }
const noteStyle: CSSProperties = { fontSize: 13, lineHeight: 1.5, marginTop: 8 }

export default function LinkedInNetworking({ api }: { api: Api }) {
  const [rules, setRules] = useState<Rules | null>(null)
  const [version, setVersion] = useState(0)
  const [saved, setSaved] = useState(false)
  const [listTexts, setListTexts] = useState({ job_titles: '', industries: '', locations: '', skills: '' })
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [samples, setSamples] = useState<Profile[]>([])
  const [events, setEvents] = useState<ActivityItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    const [current, proposals, demo, activity] = await Promise.all([
      api<RulesResponse>('/api/linkedin-lab/networking/rules'),
      api<{ items: QueueItem[] }>('/api/linkedin-lab/networking/queue'),
      api<{ profiles: Profile[] }>('/api/linkedin-lab/networking/samples'),
      api<{ events: ActivityItem[] }>('/api/linkedin-lab/networking/activity'),
    ])
    setRules(current.rules)
    setListTexts({ job_titles: separated(current.rules.job_titles), industries: separated(current.rules.industries), locations: separated(current.rules.locations), skills: separated(current.rules.skills) })
    setVersion(current.version)
    setSaved(current.version > 0)
    setQueue(proposals.items)
    setSamples(demo.profiles)
    setEvents(activity.events)
  }, [api])

  const refreshQueue = useCallback(async () => {
    const [proposals, activity] = await Promise.all([
      api<{ items: QueueItem[] }>('/api/linkedin-lab/networking/queue'),
      api<{ events: ActivityItem[] }>('/api/linkedin-lab/networking/activity'),
    ])
    setQueue(proposals.items)
    setEvents(activity.events)
  }, [api])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try { if (!cancelled) await refresh() }
      catch (err) { if (!cancelled) setError((err as Error).message || 'Unable to load networking rules.') }
    })()
    return () => { cancelled = true }
  }, [refresh])

  function change<K extends keyof Rules>(key: K, value: Rules[K]) {
    setRules(previous => previous ? { ...previous, [key]: value } : previous)
    setSaved(false)
    setNotice('Unsaved changes. Save rules before matching.')
  }

  async function save() {
    if (!rules) return
    setBusy(true); setError(''); setNotice('')
    try {
      const normalizedRules = { ...rules, job_titles: split(listTexts.job_titles), industries: split(listTexts.industries), locations: split(listTexts.locations), skills: split(listTexts.skills) }
      const result = await api<RulesResponse>('/api/linkedin-lab/networking/rules', {
        method: 'PUT',
        body: JSON.stringify({ expected_version: version, rules: normalizedRules }),
      })
      setVersion(result.version)
      setRules(result.rules)
      setListTexts({ job_titles: separated(result.rules.job_titles), industries: separated(result.rules.industries), locations: separated(result.rules.locations), skills: separated(result.rules.skills) })
      setSaved(true)
      await refreshQueue()
      setNotice(`Saved rules version ${result.version}. Older pending proposals were superseded.`)
    } catch (err) { setError((err as Error).message || 'Could not save rules. Refresh and retry.') }
    finally { setBusy(false) }
  }

  async function match() {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<{ matched: number; new_proposals: number }>('/api/linkedin-lab/networking/match', { method: 'POST' })
      await refreshQueue()
      setNotice(`${result.matched} synthetic profiles matched; ${result.new_proposals} new review item(s) queued. No LinkedIn activity occurred.`)
    } catch (err) { setError((err as Error).message || 'Could not run matching.') }
    finally { setBusy(false) }
  }

  async function decide(id: string, decision: 'approve' | 'reject') {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<QueueItem>(`/api/linkedin-lab/networking/queue/${encodeURIComponent(id)}/decision`, {
        method: 'POST', body: JSON.stringify({ decision, note: 'Reviewed in lab' }),
      })
      await refreshQueue()
      setNotice(result.status === 'approved_for_manual_action'
        ? 'Approved for manual review only. NO LinkedIn invitation was sent or accepted.'
        : 'Proposal rejected; no LinkedIn action taken.')
    } catch (err) { setError((err as Error).message || 'Could not record review decision.') }
    finally { setBusy(false) }
  }

  async function markManual(id: string, note: string) {
    setBusy(true); setError(''); setNotice('')
    try {
      await api(`/api/linkedin-lab/networking/queue/${encodeURIComponent(id)}/mark-manual`, {
        method: 'POST', body: JSON.stringify({ note }),
      })
      await refreshQueue()
      setNotice('Manual completion recorded as unverified. No API invitation was sent.')
    } catch (err) { setError((err as Error).message || 'Could not record manual completion.') }
    finally { setBusy(false) }
  }

  return <div className="guide" style={{ maxWidth: 1120 }}>
    <p className="eyebrow">LINKEDIN LAB · NETWORKING</p>
    <h1>Networking Rules & Review Queue</h1>
    <p className="muted">Save your professional networking preferences, test matching, and review proposed invitations in one place. Use either fabricated sample profiles or professional details you selected and imported. Imported data is not verified or retrieved by LinkedIn.</p>
    <div className="notice" style={{ marginTop: 12, marginBottom: 16, padding: 12, borderRadius: 10 }}>
      <b>REVIEW MODE</b> · Synthetic and imported profiles are labeled separately. No invitations are sent or accepted. “Approve” means ready for a human to act later, not executed. Real actions require authorized LinkedIn access.
    </div>

    <section className="panel workflow-form" style={{ marginTop: 16 }}>
      <div className="heading-row" style={{ marginBottom: 10 }}>
        <div><p className="eyebrow">01 · SAVE PREFERENCES</p><h2>Editable networking criteria</h2><p className="muted">Change these anytime. Saving creates a new version and expires earlier unexecuted proposals.</p></div>
        <span className="status completed">Version {version || 'not saved'}</span>
      </div>
      {rules ? <>
        <div style={formBox}>
          {([
            ['job_titles', 'Job titles', 'Physical Design Engineer, STA Engineer'],
            ['industries', 'Industries', 'Semiconductors, EDA'],
            ['locations', 'Locations', 'Noida, Bengaluru'],
            ['skills', 'Skills', 'Innovus, PrimeTime, STA'],
          ] as const).map(([key, label, placeholder]) =>
            <label key={key}>{label} <span className="muted">(comma separated)</span>
              <input value={listTexts[key]} placeholder={placeholder} onChange={e => { setListTexts(previous => ({ ...previous, [key]: e.target.value })); setSaved(false); setNotice('Unsaved changes. Save rules before matching.') }} />
            </label>
          )}
          <label>Minimum experience (years)
            <input type="number" min={0} max={60} value={rules.experience_min} onChange={e => change('experience_min', Number(e.target.value))} />
          </label>
          <label>Maximum experience (years)
            <input type="number" min={0} max={60} value={rules.experience_max} onChange={e => change('experience_max', Number(e.target.value))} />
          </label>
          <label>Minimum match score
            <input type="number" min={0} max={100} value={rules.min_score} onChange={e => change('min_score', Number(e.target.value))} />
          </label>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18, marginTop: 18 }}>
          <label className="inline-check"><input type="checkbox" checked={rules.propose_outgoing} onChange={e => change('propose_outgoing', e.target.checked)} /> Suggest outgoing invitations</label>
          <label className="inline-check"><input type="checkbox" checked={rules.propose_incoming} onChange={e => change('propose_incoming', e.target.checked)} /> Suggest accepting incoming invitations</label>
          <label className="inline-check"><input type="checkbox" checked={rules.enabled} onChange={e => change('enabled', e.target.checked)} /> Rules enabled</label>
        </div>
        <p className="muted" style={noteStyle}>Professional criteria only. Age is intentionally not used for automated connection targeting. This prototype will never send or accept invitations.</p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginTop: 16 }}>
          <button type="button" className="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Working…' : 'Save networking rules'}</button>
          <button type="button" className="secondary" disabled={busy || !saved || !rules.enabled} onClick={() => void match()}>Run synthetic matching</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => void refresh()}>Reload</button>
        </div>
      </> : <p className="muted">Loading rules…</p>}
      {error && <p className="error" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      {notice && <p className="muted" role="status" style={{ marginTop: 12 }}>{notice}</p>}
    </section>

    <LinkedInSelectedProfiles api={api} onMatched={refreshQueue} />

    <section className="panel workflow-form" style={{ marginTop: 18 }}>
      <p className="eyebrow">03 · APPROVE A MATCH</p>
      <h2>Networking review queue</h2>
      <p className="muted">Proposals are stored in the LinkedIn Lab PostgreSQL database; refresh the page to see them again. Approved items are <b>not executed</b>.</p>
      {queue.length === 0 ? <p className="muted" style={{ marginTop: 16 }}>No proposals yet. Save your rules and run matching.</p> :
        <div style={{ display: 'grid', gap: 12, marginTop: 16 }}>
          {queue.map(item => <div key={item.id} style={{ border: '1px solid #cbd5e1', borderRadius: 12, padding: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
              <div><strong>{item.candidate.name}</strong><div className="muted" style={noteStyle}>{item.candidate.title} · {item.candidate.experience} years · {item.candidate.location}</div></div>
              <div><span className="status pending_approval">{item.score}% match</span></div>
            </div>
            <p className="muted" style={noteStyle}>{item.candidate.profile_url ? (item.direction === 'incoming' ? 'User-supplied incoming profile' : 'User-supplied outgoing profile') : (item.direction === 'incoming' ? 'Synthetic incoming example' : 'Synthetic outgoing example')} · {item.candidate.skills.join(', ')}</p>
            <p className="muted" style={noteStyle}>Match evidence: {item.reasons.join(' · ')}</p>
            <p style={noteStyle}><b>Status:</b> {item.status.replaceAll('_', ' ')} · Rules v{item.rules_version}</p>
            {item.candidate.profile_url && <p style={noteStyle}>
              <a href={item.candidate.profile_url} target="_blank" rel="noopener noreferrer">Open LinkedIn profile</a>
              {' · '}Source: user-provided, not verified by LinkedIn
            </p>}
            {item.candidate.profile_url && item.status === 'approved_for_manual_action' &&
              <button type="button" className="secondary" disabled={busy}
                onClick={() => { const note = window.prompt('Describe the action you personally completed in LinkedIn. This is unverified.', 'Completed manually in LinkedIn'); if (note && note.trim().length >= 3) void markManual(item.id, note.trim()); }}>
                Mark manually completed (unverified)
              </button>}

            {item.status === 'pending_review' && <div style={{ display: 'flex', gap: 10, marginTop: 10 }}>
              <button type="button" className="primary" disabled={busy} onClick={() => void decide(item.id, 'approve')}>Approve proposal</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => void decide(item.id, 'reject')}>Reject</button>
            </div>}
          </div>)}
        </div>}
    </section>

    <section className="panel workflow-form" style={{ marginTop: 18 }}>
      <p className="eyebrow">04 · SYNTHETIC DATA</p>
      <h2>Example profiles in this test</h2>
      <p className="muted">These {samples.length} fictitious profiles let you validate matching filters before any account integration.</p>
      <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
        {samples.map(profile => <div key={profile.id} className="muted" style={{ fontSize: 13 }}><b>{profile.name}</b> — {profile.title} · {profile.location} · {profile.experience} years · {profile.direction}</div>)}
      </div>
    </section>

    <section className="panel workflow-form" style={{ marginTop: 18 }}>
      <p className="eyebrow">05 · AUDIT</p>
      <h2>Saved activity</h2>
      {events.length === 0 ? <p className="muted">No history yet.</p> : events.map(entry =>
        <p key={entry.id} className="muted" style={noteStyle}>{new Date(entry.created_at).toLocaleString()} · <b>{entry.event.replaceAll('_', ' ')}</b> · {entry.actor}</p>
      )}
    </section>
  </div>
}

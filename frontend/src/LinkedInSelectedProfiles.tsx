import { useCallback, useEffect, useState, type CSSProperties } from 'react'

type Api = <T,>(path: string, options?: RequestInit) => Promise<T>
type ImportedProfile = {
  id: string
  name: string
  title: string
  profile_url: string
  experience: number
  location: string
  industry: string
  skills: string[]
  direction: 'outgoing' | 'incoming'
  source: 'user_selected'
}
type ImportResult = { submitted: number; new_profiles: number; duplicates: number }

const note: CSSProperties = { fontSize: 13, lineHeight: 1.5, marginTop: 9 }
const SAMPLE_CSV = 'profile_url,name,title,experience,location,industry,skills,direction\nhttps://www.linkedin.com/in/example-profile/,Example Profile,Physical Design Engineer,5,Noida,Semiconductors,Innovus|STA,outgoing'

export default function LinkedInSelectedProfiles({ api, onMatched }: { api: Api; onMatched: () => Promise<void> }) {
  const [csvText, setCsvText] = useState('')
  const [profiles, setProfiles] = useState<ImportedProfile[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    const response = await api<{ profiles: ImportedProfile[] }>('/api/linkedin-lab/networking/profiles')
    setProfiles(response.profiles)
  }, [api])

  useEffect(() => {
    void refresh().catch(err => setError((err as Error).message || 'Unable to load selected profiles.'))
  }, [refresh])

  async function importCsv() {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<ImportResult>('/api/linkedin-lab/networking/profiles/import-csv', {
        method: 'POST', body: JSON.stringify({ csv_text: csvText }),
      })
      await refresh()
      setNotice(`Imported ${result.new_profiles} selected profiles (${result.duplicates} duplicates). No LinkedIn API call was made.`)
      setCsvText('')
    } catch (err) { setError((err as Error).message || 'Import failed.') }
    finally { setBusy(false) }
  }

  async function matchImported() {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<{ matched: number; new_proposals: number }>('/api/linkedin-lab/networking/match-imported', { method: 'POST' })
      await onMatched()
      setNotice(`${result.matched} user-supplied profiles match your saved rules; ${result.new_proposals} new proposals added to the review queue. No invitations sent.`)
    } catch (err) { setError((err as Error).message || 'Matching failed.') }
    finally { setBusy(false) }
  }

  async function removeProfile(profile: ImportedProfile) {
    if (!window.confirm(`Remove selected profile "${profile.name}"? Pending proposals for this profile will be superseded.`)) return
    setBusy(true); setError(''); setNotice('')
    try {
      await api(`/api/linkedin-lab/networking/profiles/${encodeURIComponent(profile.id)}`, { method: 'DELETE' })
      await refresh()
      await onMatched()
      setNotice('Selected profile removed; outstanding review items marked superseded.')
    } catch (err) { setError((err as Error).message || 'Delete failed.') }
    finally { setBusy(false) }
  }

  async function loadFile(file?: File) {
    if (!file) return
    setError('')
    if (file.size > 100000) {
      setError('CSV is too large (maximum 100 KB).')
      return
    }
    setCsvText(await file.text())
  }

  return <section className="panel workflow-form" style={{ marginTop: 18 }}>
    <p className="eyebrow">02 · USER-SELECTED PROFILES</p>
    <h2>Import professional profiles</h2>
    <p className="muted">Paste CSV or choose a CSV file containing details of LinkedIn profiles you selected. These are <b>your own supplied records</b>, not profiles retrieved or verified by LinkedIn. Matching runs against your saved Networking Rules.</p>
    <p className="muted" style={note}>Required columns: <code>profile_url,name,title,experience,location,industry,skills</code>. Optional: <code>direction</code> (incoming/outgoing). Separate multiple skills with <code>|</code>. Do not include private contact details, age, or credentials.</p>
    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', margin: '12px 0' }}>
      <label>Load CSV file
        <input type="file" accept=".csv,text/csv" disabled={busy} onChange={event => void loadFile(event.target.files?.[0])} />
      </label>
      <button type="button" className="secondary" disabled={busy} onClick={() => setCsvText(SAMPLE_CSV)}>Show example format</button>
    </div>
    <label>Selected profile CSV
      <textarea rows={5} value={csvText} onChange={e => setCsvText(e.target.value)} placeholder="profile_url,name,title,experience,location,industry,skills,direction" maxLength={100000} />
    </label>
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginTop: 12 }}>
      <button type="button" className="primary" disabled={busy || !csvText.trim()} onClick={() => void importCsv()}>Import selected profiles</button>
      <button type="button" className="secondary" disabled={busy || profiles.length === 0} onClick={() => void matchImported()}>Match imported profiles</button>
      <button type="button" className="secondary" disabled={busy} onClick={() => void refresh()}>Refresh profiles</button>
    </div>
    {error && <p className="error" role="alert" style={note}>{error}</p>}
    {notice && <p className="muted" role="status" style={note}>{notice}</p>}
    <h3 style={{ marginTop: 18 }}>Selected profiles ({profiles.length})</h3>
    {profiles.length === 0 ? <p className="muted">No imported profiles yet. Import a small CSV with verified-by-you professional information.</p> :
      <div style={{ display: 'grid', gap: 10, marginTop: 12 }}>
        {profiles.map(p => <div key={p.id} style={{ border: '1px solid #cbd5e1', borderRadius: 10, padding: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <div><strong>{p.name}</strong><p className="muted" style={note}>{p.title} · {p.experience} years · {p.location} · {p.direction}</p></div>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <a className="secondary" href={p.profile_url} target="_blank" rel="noopener noreferrer">Open LinkedIn profile</a>
              <button type="button" className="secondary" disabled={busy} onClick={() => void removeProfile(p)}>Remove</button>
            </div>
          </div>
          <p className="muted" style={note}>{p.industry} · {p.skills.join(', ')} · Source: user-supplied</p>
        </div>)}
      </div>}
    <p className="muted" style={note}>No profile scraping, automatic invitations, acceptances, or messaging. An approved review item is a recommendation only; opening LinkedIn requires your own action.</p>
  </section>
}

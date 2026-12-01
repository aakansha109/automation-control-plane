import LinkedInEngagementMonitor from './LinkedInEngagementMonitor'
import { useCallback, useEffect, useState, type FormEvent } from 'react'

type Api = <T>(path: string, options?: RequestInit) => Promise<T>
type Props = { api: Api; onOpenRun: (id: string) => void; onPublisher: () => void }
type Status = { claude_connected: boolean; apify_connected: boolean }
type Tab = 'post' | 'calendar' | 'analysis' | 'monitor'

function Field({ label, value, onChange, multiline = false, rows = 3, hint = '', maxLength = 2000 }: {
  label: string; value: string; onChange: (v: string) => void;
  multiline?: boolean; rows?: number; hint?: string; maxLength?: number
}) {
  return <label style={{ display: 'block', marginBottom: 14 }}>
    <span style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>{label}</span>
    {multiline ? <textarea rows={rows} value={value} placeholder={hint} maxLength={maxLength}
      onChange={e => onChange(e.target.value)} style={{ width: '100%' }} /> :
      <input value={value} placeholder={hint} maxLength={maxLength}
        onChange={e => onChange(e.target.value)} style={{ width: '100%' }} />}
  </label>
}

export default function LinkedInContentStudio({ api, onOpenRun, onPublisher }: Props) {
  const [tab, setTab] = useState<Tab>('post')
  const [status, setStatus] = useState<Status | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [topic, setTopic] = useState('')
  const [audience, setAudience] = useState('Semiconductor, VLSI and AI engineers')
  const [goal, setGoal] = useState('Share technical insight and encourage discussion')
  const [tone, setTone] = useState('Practical and professional')
  const [cta, setCta] = useState('Ask a thoughtful question')
  const [facts, setFacts] = useState('')
  const [draft, setDraft] = useState('')
  const [calendar, setCalendar] = useState('')
  const [postUrl, setPostUrl] = useState('')
  const [postText, setPostText] = useState('')
  const [comments, setComments] = useState('')
  const [focus, setFocus] = useState('Relevant technical discussion and genuine questions')
  const [analysis, setAnalysis] = useState('')
  const [comment, setComment] = useState('')
  const [replies, setReplies] = useState('')
  const [fetchApproved, setFetchApproved] = useState(false)
  const [includeComments, setIncludeComments] = useState(false)
  const [secondApproved, setSecondApproved] = useState(false)

  const refreshStatus = useCallback(async () => {
    const data = await api<Status>('/api/linkedin-lab/content/status')
    setStatus(data)
  }, [api])
  useEffect(() => { void refreshStatus().catch(e => setError((e as Error).message)) }, [refreshStatus])

  async function action<T>(path: string, payload: object): Promise<T | null> {
    setError(''); setNotice(''); setBusy(true)
    try {
      return await api<T>(path, { method: 'POST', body: JSON.stringify(payload) })
    } catch (e) {
      setError((e as Error).message || 'Request failed')
      return null
    } finally { setBusy(false) }
  }

  async function createPost(e: FormEvent) {
    e.preventDefault()
    const r = await action<{ draft: string; model: string }>('/api/linkedin-lab/content/generate', {
      topic, audience, goal, tone, call_to_action: cta, source_facts: facts,
    })
    if (r) { setDraft(r.draft); setNotice(`Draft generated with ${r.model}. Review and edit before approval.`) }
  }

  async function submitPost() {
    const r = await action<{ run_id: string }>('/api/linkedin-lab/content/queue', {
      topic, draft, account_id: 'linkedin-content-studio',
    })
    if (r) {
      setNotice('Draft submitted to the existing approval queue. It has NOT been published.')
      onOpenRun(r.run_id)
    }
  }

  async function createPlan(e: FormEvent) {
    e.preventDefault()
    const r = await action<{ plan: string }>('/api/linkedin-lab/content/plan', {
      theme: topic, audience, goal, source_facts: facts,
    })
    if (r) setCalendar(r.plan)
  }

  async function analyze(e: FormEvent) {
    e.preventDefault()
    const r = await action<{ analysis: string }>('/api/linkedin-lab/content/analyze', {
      post_text: postText, comment_text: comments, focus,
    })
    if (r) setAnalysis(r.analysis)
  }

  async function draftComment() {
    const r = await action<{ replies: string }>('/api/linkedin-lab/content/comment-reply', {
      post_text: postText, comment_text: comment, reply_goal: 'Helpful, non-promotional engagement',
    })
    if (r) setReplies(r.replies)
  }

  async function fetchPublic() {
    const r = await action<{ post_text: string; comment_text: string; comments_included: boolean; source: string }>('/api/linkedin-lab/content/fetch-public', {
      url: postUrl, confirm_paid_fetch: fetchApproved,
      include_public_comments: includeComments, confirm_second_paid_fetch: secondApproved,
    })
    if (r) {
      setPostText(r.post_text); if (r.comments_included) setComments(r.comment_text); setAnalysis(''); setReplies('')
      setNotice(r.comments_included ? 'Public post and comment excerpts retrieved. Verify before analysis.' : 'Public post retrieved. No comments available; paste comments manually.')
      setFetchApproved(false); setSecondApproved(false)
    }
  }

  return <div className="panel" style={{ maxWidth: 1040, padding: 24 }}>
    <p className="eyebrow">LINKEDIN CONTENT & ENGAGEMENT</p>
    <h1>LinkedIn Content Studio</h1>
    <p className="muted">Draft credible posts, plan content, and analyze public discussions. Nothing publishes or replies automatically.</p>
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, margin: '16px 0' }}>
      <span><strong>Claude:</strong> {status?.claude_connected ? 'Connected' : 'Not connected'}</span>
      <span><strong>Optional Apify:</strong> {status?.apify_connected ? 'Configured' : 'Not configured (paste mode available)'}</span>
      <button className="secondary" onClick={() => void refreshStatus().catch(e => setError((e as Error).message))}>Refresh status</button>
      <button className="secondary" onClick={onPublisher}>Open LinkedIn Publisher</button>
    </div>
    <div role="tablist" aria-label="Content Studio tools" style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '18px 0' }}>
      {([['post','Create post'], ['calendar','7-day calendar'], ['analysis','Manual analysis'], ['monitor','Engagement monitor']] as const).map(([value, label]) =>
        <button role="tab" aria-selected={tab === value} key={value} className={tab === value ? 'primary' : 'secondary'} onClick={() => { setTab(value); setError(''); setNotice('') }}>{label}</button>)}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}

    {tab === 'post' && <>
      <h2>AI LinkedIn Post Creator</h2>
      <form onSubmit={e => void createPost(e)}>
        <Field label="Topic or main message" value={topic} onChange={setTopic} multiline rows={3} maxLength={2000} hint="Example: What engineers should know about AI-assisted timing closure" />
        <Field label="Target audience" value={audience} onChange={setAudience} maxLength={160} />
        <Field label="Goal" value={goal} onChange={setGoal} maxLength={160} />
        <Field label="Voice / tone" value={tone} onChange={setTone} maxLength={100} />
        <Field label="Call to action" value={cta} onChange={setCta} maxLength={250} />
        <Field label="Optional verified facts (do not invent metrics)" value={facts} onChange={setFacts} multiline rows={3} maxLength={4000} />
        <button className="primary" disabled={busy || topic.trim().length < 3 || !status?.claude_connected}>{busy ? 'Generating…' : 'Generate AI post draft'}</button>
      </form>
      {draft && <section style={{ marginTop: 20 }}>
        <h2>Editable draft</h2>
        <textarea aria-label="Editable post draft" rows={13} maxLength={3000} value={draft} onChange={e => setDraft(e.target.value)} style={{ width: '100%' }} />
        <p className="muted">{draft.length}/3000 characters · No post has been sent</p>
        <button className="primary" onClick={() => void submitPost()} disabled={busy || draft.trim().length < 1 || draft.length > 3000}>
          Send to existing approval queue
        </button>
        <p className="muted">After approval and worker finalization, the post appears under LinkedIn Publisher. Publishing requires another explicit confirmation.</p>
      </section>}
    </>}

    {tab === 'calendar' && <>
      <h2>Seven-day content plan</h2>
      <form onSubmit={e => void createPlan(e)}>
        <Field label="Campaign theme" value={topic} onChange={setTopic} multiline rows={3} maxLength={1500} hint="AI-assisted semiconductor engineering, career development, project learning" />
        <Field label="Audience" value={audience} onChange={setAudience} maxLength={160} />
        <Field label="Goal" value={goal} onChange={setGoal} maxLength={180} />
        <Field label="Verified context (optional)" value={facts} onChange={setFacts} multiline rows={3} maxLength={3000} />
        <button className="primary" disabled={busy || topic.trim().length < 3 || !status?.claude_connected}>{busy ? 'Planning…' : 'Generate 7-day plan'}</button>
      </form>
      {calendar && <div style={{ marginTop: 18 }}><h2>Editable weekly plan</h2>
        <textarea aria-label="Seven day plan" rows={19} value={calendar} onChange={e => setCalendar(e.target.value)} style={{ width: '100%' }} />
        <p className="muted">Planning only. Nothing is scheduled for publishing.</p></div>}
    </>}

    {tab === 'monitor' && <LinkedInEngagementMonitor api={api} />}

    {tab === 'analysis' && <>
      <h2>Public post & comment analysis</h2>
      <p className="muted">Paste public text, or optionally retrieve one public post using Apify. No private inbox, private profiles, connection requests, or covert browsing.</p>
      <Field label="Public LinkedIn post URL (optional)" value={postUrl} onChange={setPostUrl} maxLength={1200} hint="https://www.linkedin.com/posts/..." />
      {status?.apify_connected && <div style={{ marginBottom: 18 }}>
        <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={fetchApproved} onChange={e => setFetchApproved(e.target.checked)} /> I authorize one potentially billed Apify fetch of this public post</label>
        <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={includeComments} onChange={e => { setIncludeComments(e.target.checked); setSecondApproved(false) }} /> Also retrieve up to 20 public comments (a separate actor call)</label>
        {includeComments && <label style={{ display: 'block', marginBottom: 8 }}><input type="checkbox" checked={secondApproved} onChange={e => setSecondApproved(e.target.checked)} /> I authorize the second potentially billed Apify comments fetch</label>}
        <button className="secondary" disabled={busy || !fetchApproved || (includeComments && !secondApproved) || !postUrl.startsWith('https://')} onClick={() => void fetchPublic()}>{busy ? 'Retrieving…' : 'Fetch public post via Apify'}</button>
      </div>}
      <form onSubmit={e => void analyze(e)}>
        <Field label="Public post content (required)" value={postText} onChange={setPostText} multiline rows={6} maxLength={12000} />
        <Field label="Public comment excerpts (optional; paste only content you can view)" value={comments} onChange={setComments} multiline rows={6} maxLength={12000} />
        <Field label="Analysis objective" value={focus} onChange={setFocus} maxLength={200} />
        <button className="primary" disabled={busy || postText.trim().length < 15 || !status?.claude_connected}>{busy ? 'Analyzing…' : 'Analyze public engagement'}</button>
      </form>
      {analysis && <section style={{ marginTop: 16 }}><h2>Evidence-based analysis</h2>
        <textarea aria-label="Engagement analysis" rows={14} readOnly value={analysis} style={{ width: '100%' }} />
        <p className="muted">Based only on supplied public content, not on unobserved engagement metrics.</p></section>}
      <section style={{ marginTop: 20, paddingTop: 10, borderTop: '1px solid #ddd' }}>
        <h2>Draft a public comment reply</h2>
        <Field label="Specific comment to respond to" value={comment} onChange={setComment} multiline rows={4} maxLength={5000} />
        <button className="secondary" disabled={busy || postText.trim().length < 15 || comment.trim().length < 2 || !status?.claude_connected} onClick={() => void draftComment()}>{busy ? 'Drafting…' : 'Generate two reply options'}</button>
        {replies && <div style={{ marginTop: 16 }}>
          <textarea aria-label="Draft comment replies" rows={9} value={replies} onChange={e => setReplies(e.target.value)} style={{ width: '100%' }} />
          <p className="muted">Draft only. The current Publisher supports approved POSTS; it does not post comment replies. Review and post manually.</p>
        </div>}
      </section>
    </>}
  </div>
}

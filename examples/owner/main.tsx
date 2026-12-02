import { useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { OwnerOperations } from './operations'
import { BusinessAssistant } from './assistant'
import { OwnerNotifications } from './notifications'
import './style.css'

const tools = ['search_products', 'get_product_details', 'search_knowledge_base', 'get_business_info']
type Config = {
  name: string; agent_name: string; welcome: string; brand_color: string; suggested_questions: string[]
  support_enabled?: boolean; contact: string; hours: string; allowed_origins: string[]; enabled_tools: string[]
}
type Draft = { config: Config; website: string; timezone: string; tone: string; position: string; low_stock_threshold?: number }
type Revision = { id: string; created_at: string }
type Business = { public_id: string; name: string; published: boolean }
type Job = { id: string; kind: string; status: string; preview?: unknown; error?: string }

const navigation = [
  { label: 'Run your business', items: [['assistant', 'Business assistant'], ['notifications', 'Notifications'], ['reports', 'Support & reports']] },
  { label: 'Set up your website assistant', items: [['settings', 'Assistant settings'], ['knowledge', 'Products & knowledge'], ['publish', 'Publish & embed']] },
] as const
type View = (typeof navigation)[number]['items'][number][0]

function Portal() {
  const [view, setView] = useState<View>('assistant')
  const [showCreate, setShowCreate] = useState(false)
  const [savedDraft, setSavedDraft] = useState('')
  const [published, setPublished] = useState(false)
  const [token, setToken] = useState('')
  const [businesses, setBusinesses] = useState<Business[]>([])
  const [tenant, setTenant] = useState('')
  const [draft, setDraft] = useState<Draft>()
  const [version, setVersion] = useState(0)
  const [revisions, setRevisions] = useState<Revision[]>([])
  const [snippet, setSnippet] = useState('')
  const [previewMessage, setPreviewMessage] = useState('')
  const [previewAnswer, setPreviewAnswer] = useState('')
  const [jobs, setJobs] = useState<Job[]>([])
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const dirty = draft !== undefined && savedDraft !== JSON.stringify(draft)
  const path = '/v1/owner/businesses' + (tenant ? '/' + tenant : '')
  async function request<T>(url: string, method = 'GET', data?: object, bearer = token): Promise<T> {
    const response = await fetch(url, {
      method, signal: AbortSignal.timeout(60000),
      headers: { ...(bearer ? { Authorization: 'Bearer ' + bearer } : {}),
        ...(data ? { 'Content-Type': 'application/json' } : {}) },
      body: data ? JSON.stringify(data) : undefined,
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.message || 'Request failed.')
    return result as T
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setProblem(''); setNotice('')
    try { await action() } catch (error) { setProblem((error as Error).message) }
    finally { setBusy(false) }
  }
  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget, (event.nativeEvent as SubmitEvent).submitter)
    const action = String(form.get('action') || 'login')
    const credentials = { email: form.get('email'), password: form.get('password') }
    void run(async () => {
      const result = await request<{ access_token?: string }>('/v1/owner/auth/' + action, 'POST', credentials, '')
      if (!result.access_token) { setNotice('Check the local email inbox to verify your account, then sign in.'); return }
      const memberships = await request<Business[]>('/v1/owner/businesses', 'GET', undefined, result.access_token)
      setToken(result.access_token); setBusinesses(memberships); setShowCreate(memberships.length === 0)
    })
  }
  async function load(id: string, published?: boolean) {
    const root = '/v1/owner/businesses/' + id
    const [result, imports] = await Promise.all([
      request<{ draft: Draft; version: number; publications: Revision[] }>(root + '/config'),
      request<Job[]>(root + '/imports'),
    ])
    setTenant(id)
    setDraft(result.draft)
    setSavedDraft(JSON.stringify(result.draft))
    if (published !== undefined) setPublished(published)
    setVersion(result.version)
    setRevisions(result.publications)
    setJobs(imports)
    setSnippet(''); setPreviewAnswer(''); setPreviewMessage('')
  }
  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const public_id = String(form.get('id'))
    const name = String(form.get('name'))
    const config: Config = { name, agent_name: name + ' assistant', welcome: 'How can I help?',
      brand_color: '#294638', suggested_questions: ['What are your hours?'], contact: String(form.get('contact')),
      hours: '', allowed_origins: [String(form.get('origin'))], enabled_tools: tools }
    void run(async () => {
      await request('/v1/owner/businesses', 'POST', { public_id, config })
      setBusinesses(await request<Business[]>('/v1/owner/businesses'))
      await load(public_id, false); setShowCreate(false); setView('settings')
    })
  }
  function config<K extends keyof Config>(key: K, value: Config[K]) {
    setDraft(current => current && { ...current, config: { ...current.config, [key]: value } })
  }
  function submitImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void run(async () => {
      const kind = String(data.get('kind'))
      const file = data.get('file')
      let content = String(data.get('content') || '')
      if (file instanceof File && file.size) {
        if (file.size > 524288) throw new Error('Choose a file under 512 KiB.')
        content = kind === 'pdf' ? btoa(Array.from(new Uint8Array(await file.arrayBuffer()), byte => String.fromCharCode(byte)).join('')) : await file.text()
      }
      await request(path + '/imports', 'POST', { kind, source: data.get('source'), content })
      setJobs(await request<Job[]>(path + '/imports'))
    })
  }
  return <>
    <header className="portal-header"><h1>Business workspace</h1></header>
    {problem && <p role="alert">{problem}</p>}
    {notice && <p role="status">{notice}</p>}
    {!token ? <section className="sign-in"><h2>Owner sign-in</h2><form onSubmit={login}>
      <label>Email<input name="email" type="email" required /></label>
      <label>Password<input name="password" type="password" minLength={8} required /></label>
      <div className="actions"><button disabled={busy} name="action" value="login">Sign in</button>
      <button disabled={busy} name="action" value="signup">Create account</button></div>
    </form></section> : <>
    <div className="business-bar"><div className="business-picker" aria-label="Your businesses">
      <span>Business</span>
      {businesses.map(item => <button key={item.public_id} type="button"
        data-testid={'business-' + item.public_id} aria-pressed={tenant === item.public_id} disabled={busy}
        onClick={() => void run(() => load(item.public_id, item.published))}>
        {item.name}
        {businesses.some(other => other.public_id !== item.public_id && other.name === item.name) &&
          <small className="business-id">{item.public_id}</small>}
      </button>)}
    </div><button className="secondary" type="button" disabled={busy} onClick={() => void run(async () => {
      try { await request('/v1/owner/auth/logout/session', 'POST') } finally {
        setToken(''); setView('assistant'); setDraft(undefined); setTenant(''); setBusinesses([]); setSnippet(''); setJobs([]); setPreviewAnswer(''); setPreviewMessage('')
      }
    })}>Sign out</button></div>
    <details className="create-business" open={showCreate} onToggle={event => setShowCreate(event.currentTarget.open)}>
      <summary>Add a business</summary>
      <form onSubmit={create} className="field-grid">
      <label>Business ID<input name="id" pattern="[a-z0-9][a-z0-9-]{0,63}" required /></label>
      <label>Business name<input name="name" required maxLength={120} /></label>
      <label>Public contact<input name="contact" required maxLength={160} /></label>
      <label>Website origin<input name="origin" type="url" placeholder="http://localhost:5177" required /></label>
      <button disabled={busy}>Create business</button>
      </form></details>
    {!draft && businesses.length > 0 && <section className="empty-workspace"><h2>Choose a business</h2><p>Select a business above to open its workspace.</p></section>}
    {draft && <div className="workspace">
      <nav className="workspace-nav" aria-label="Workspace">
        {navigation.map(group => <div key={group.label}>
          <h2>{group.label}</h2>
          {group.items.map(([key, label]) => <button key={key} type="button" aria-pressed={view === key}
            aria-controls={'workspace-' + key} onClick={() => setView(key)}>{label}</button>)}
        </div>)}
      </nav>
      <div className="workspace-content">
      <div id="workspace-settings" hidden={view !== 'settings'}>
      <section><h2>Assistant settings</h2><p>Configure the chat customers see on your website. Save changes here, then publish them when ready.</p>
        <h3>Business details</h3>
        <div className="field-grid">
        <label>Business name<input value={draft.config.name} onChange={e => config('name', e.target.value)} /></label>
        <label>Assistant name<input value={draft.config.agent_name} onChange={e => config('agent_name', e.target.value)} /></label>
        <label>Website<input value={draft.website} onChange={e => setDraft({ ...draft, website: e.target.value })} /></label>
        <label>Public contact<input value={draft.config.contact} onChange={e => config('contact', e.target.value)} /></label>
        <label>Hours<input value={draft.config.hours} onChange={e => config('hours', e.target.value)} /></label>
        </div>
        <h3>Customer chat</h3>
        <div className="field-grid">
        <label>Welcome message<textarea value={draft.config.welcome} onChange={e => config('welcome', e.target.value)} /></label>
        <label>Brand color<input type="color" value={draft.config.brand_color} onChange={e => config('brand_color', e.target.value)} /></label>
        <label>Tone<select value={draft.tone} onChange={e => setDraft({ ...draft, tone: e.target.value })}>
          <option value="friendly">Friendly</option><option value="formal">Formal</option><option value="concise">Concise</option>
        </select></label>
        <label>Widget position<select value={draft.position} onChange={e => setDraft({ ...draft, position: e.target.value })}>
          <option value="right">Right</option><option value="left">Left</option>
        </select></label>
        <label>Suggested questions, one per line<textarea value={draft.config.suggested_questions.join('\n')}
          onChange={e => config('suggested_questions', e.target.value.split('\n'))} /></label>
        <label><input type="checkbox" checked={!!draft.config.support_enabled} onChange={e => config('support_enabled', e.target.checked)} /> Offer customer support requests</label>
        </div>
        <details className="advanced-settings"><summary>Advanced settings</summary>
        <div className="field-grid">
        <label>Timezone<input value={draft.timezone} onChange={e => setDraft({ ...draft, timezone: e.target.value })} /></label>
        <label>Low-stock threshold<input type="number" min={1} max={9999} value={draft.low_stock_threshold ?? 3}
          onChange={e => setDraft({ ...draft, low_stock_threshold: Number(e.target.value) })} /></label>
        <label>Approved origins, one per line<textarea value={draft.config.allowed_origins.join('\n')}
          onChange={e => config('allowed_origins', e.target.value.split('\n'))} /></label>
        <fieldset><legend>Assistant tools</legend>{tools.map(tool => <label key={tool}>
          <input type="checkbox" checked={draft.config.enabled_tools.includes(tool)} onChange={e =>
            config('enabled_tools', e.target.checked ? [...draft.config.enabled_tools, tool] : draft.config.enabled_tools.filter(t => t !== tool))} />{tool.replaceAll('_', ' ')}
        </label>)}</fieldset>
        </div></details>
        <h3>Private preview</h3>
        <div className="preview" aria-label="Private draft preview" style={{ borderTopColor: draft.config.brand_color }}>
          <strong>{draft.config.agent_name}</strong><p>{draft.config.welcome}</p>
          <ul>{draft.config.suggested_questions.filter(Boolean).map((q, i) => <li key={i}>{q}</li>)}</ul>
          <label>Ask the saved draft<input maxLength={1200} value={previewMessage} onChange={e => setPreviewMessage(e.target.value)} /></label>
          <button disabled={busy || !previewMessage.trim()} onClick={() => void run(async () => {
            const answer = await request<{message: string}>(path + '/config/preview', 'POST', { message: previewMessage })
            setPreviewAnswer(answer.message)
          })}>Try draft chat</button>
          {previewAnswer && <p role="status">{previewAnswer}</p>}
        </div>
        <div className="actions"><button disabled={busy} onClick={() => void run(async () => {
          const result = await request<{ version: number }>(path + '/config', 'PATCH', { ...draft,
            config: { ...draft.config, allowed_origins: draft.config.allowed_origins.map(s => s.trim()).filter(Boolean),
              suggested_questions: draft.config.suggested_questions.map(s => s.trim()).filter(Boolean) }, expected_version: version })
          setVersion(result.version); setSavedDraft(JSON.stringify(draft)); setNotice('Draft saved.')
        })}>Save draft</button>
        <button className="secondary" onClick={() => setView('publish')}>Go to publish & embed</button></div>
      </section></div>
      <div id="workspace-publish" hidden={view !== 'publish'}><section><h2>Publish &amp; embed</h2>
        <p>{published ? 'A version is live on your website.' : 'This assistant has not been published.'}</p>
        {dirty && <p>Save your changes in Assistant settings before publishing.</p>}
        <div className="actions">
        <button disabled={busy || dirty} onClick={() => void run(async () => {
          await request(path + '/publish', 'POST', { expected_version: version })
          setBusinesses(items => items.map(item => item.public_id === tenant ? { ...item, published: true } : item)); await load(tenant, true); setNotice('Published the saved draft.')
        })}>Publish saved draft</button></div>
        {revisions.length > 0 && <h3>Published versions</h3>}
        {revisions.map(revision => <button disabled={busy} key={revision.id} onClick={() => void run(async () => {
          await request(path + '/revert', 'POST', { publication_id: revision.id }); await load(tenant); setNotice('Revision restored.')
        })}>Restore {new Date(revision.created_at).toLocaleString()}</button>)}
      </section>
      <section><h2>Website embed</h2>
        <button disabled={busy || !published} onClick={() => void run(async () => setSnippet((await request<{ snippet: string }>(path + '/embed')).snippet))}>Get published snippet</button>
        {snippet && <><label>Embed snippet<textarea readOnly value={snippet} /></label>
          <button disabled={busy || !published} onClick={() => void run(async () => {
            await navigator.clipboard.writeText(snippet); setNotice('Snippet copied.')
          })}>Copy snippet</button></>}
      </section>
      </div><div id="workspace-knowledge" hidden={view !== 'knowledge'}><section><h2>Products &amp; knowledge</h2><p>Import a catalogue or reference material, then review and approve it for the assistant to use.</p><form onSubmit={submitImport}>
        <label>Kind<select aria-label="Kind" name="kind"><option value="csv">Catalogue CSV</option><option value="txt">Text</option>
          <option value="pdf">PDF</option><option value="url">Public website</option></select></label>
        <label>Source label or public URL<input name="source" required maxLength={500} /></label>
        <label>File<input name="file" type="file" accept=".csv,.txt,.pdf" /></label>
        <label>Or paste CSV or text<textarea name="content" /></label>
        <button disabled={busy}>Stage import</button>
      </form>
      {jobs.map(job => <div key={job.id}><strong>{job.status}</strong>
        {job.error && <p>{job.error}</p>}<pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(job.preview, null, 2)}</pre>
        {job.status === 'review' && <button disabled={busy} onClick={() => void run(async () => {
          await request(path + '/imports/' + job.id + '/approve', 'POST')
          setJobs(await request<Job[]>(path + '/imports'))
        })}>Approve import</button>}
        {job.status === 'failed' && <button disabled={busy} onClick={() => void run(async () => {
          await request(path + '/imports/' + job.id + '/retry', 'POST')
          setJobs(await request<Job[]>(path + '/imports'))
        })}>Retry import</button>}
        {job.status === 'approved' && job.kind === 'url' && <button disabled={busy} onClick={() => void run(async () => {
          await request(path + '/imports/' + job.id + '/refresh', 'POST')
          setJobs(await request<Job[]>(path + '/imports'))
        })}>Refresh URL</button>}
        {job.status === 'approved' && <button disabled={busy} onClick={() => void run(async () => {
          await request(path + '/imports/' + job.id, 'DELETE')
          setJobs(await request<Job[]>(path + '/imports'))
        })}>Remove approved source</button>}
      </div>)}
      </section>
      </div>
      <div id="workspace-assistant" hidden={view !== 'assistant'}>
        <BusinessAssistant key={path + "/assistant"} path={path} request={request} openReports={target => {
          setView('reports')
          requestAnimationFrame(() => document.getElementById(target)?.scrollIntoView({ block: 'start' }))
        }} />
      </div>
      <div id="workspace-reports" hidden={view !== 'reports'}><OwnerOperations key={path + "/operations"} path={path} request={request} /></div>
      <div id="workspace-notifications" hidden={view !== 'notifications'}><OwnerNotifications key={path + "/notifications"} path={path} request={request} /></div>
      </div>
    </div>}
    </>}
  </>
}

createRoot(document.getElementById('root')!).render(<Portal />)

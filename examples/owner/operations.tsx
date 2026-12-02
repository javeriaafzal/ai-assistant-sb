import { useState } from 'react'

type Request = <T>(url: string, method?: string, data?: object) => Promise<T>
type Ticket = { id: string; reason: string; summary: string; contact: string | null; status: string; captured_at?: string }
type Analytics = {
  start: string; end: string; timezone: string
  sessions: Record<string, number>
  runs: Record<string, number | null>
  tools: { status: string; total: number }[]
  sales: { status: string; currency: string; orders: number; total_minor: number }[]
  conversion: Record<string, { starts: number; confirmed: number }>
  estimated_ai_cost: null
}

export function OwnerOperations({ path, request }: { path: string; request: Request }) {
  const [inbox, setInbox] = useState<Ticket[]>()
  const [analytics, setAnalytics] = useState<Analytics>()
  const [days, setDays] = useState('30')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function run(action: () => Promise<void>) {
    setPending(true); setError('')
    try { await action() } catch (failure) { setError((failure as Error).message) }
    finally { setPending(false) }
  }
  const loadInbox = async () => setInbox(await request<Ticket[]>(path + '/escalations'))
  return <>
    {error && <p role="alert">{error}</p>}
    <section id="owner-inbox"><h2>Private support inbox</h2>
      <button disabled={pending} onClick={() => void run(loadInbox)}>Load support requests</button>
      {inbox && !inbox.length && <p>No support requests.</p>}
      {inbox?.map(item => <article key={item.id}>
        <h3>{item.reason.replaceAll('_', ' ')}</h3><p>{item.summary}</p>
        {item.contact && <p>Shared contact · {item.contact}</p>}
        {item.captured_at && <p>Notification captured locally</p>}
        <label>Request status<select aria-label="Request status" value={item.status} disabled={pending}
          onChange={event => {
            const status = event.target.value
            void run(async () => {
              await request(path + '/escalations/' + item.id, 'PATCH', { status })
              await loadInbox()
            })
          }}>
          <option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option>
        </select></label>
      </article>)}
    </section>
    <section id="owner-analytics"><h2>Assistant analytics</h2>
      <label>Reporting days<select aria-label="Reporting days" value={days} onChange={e => setDays(e.target.value)}>
        <option value="7">7</option><option value="30">30</option><option value="90">90</option>
      </select></label>
      <button disabled={pending} onClick={() => void run(async () =>
        setAnalytics(await request<Analytics>(path + '/analytics?days=' + days)))}>Load analytics</button>
      {analytics && <>
        <p>{analytics.start.slice(0, 10)} to {analytics.end.slice(0, 10)} · {analytics.timezone}</p>
        <h3>Conversation outcomes</h3>
        <dl>{Object.entries(analytics.sessions).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
        <h3>Checkout cohorts</h3>
        {Object.entries(analytics.conversion).map(([mode, group]) => <p key={mode}>
          {mode.replaceAll('_', ' ')} · {group.confirmed} of {group.starts} started checkouts confirmed
        </p>)}
        <h3>Demo sales totals</h3>
        {analytics.sales.map(row => <p key={row.status + row.currency}>
          {row.status.replaceAll('_', ' ')} · {row.orders} orders · {(row.total_minor / 100).toFixed(2)} {row.currency}
        </p>)}
        <h3>Agent runs</h3>
        <dl>{Object.entries(analytics.runs).map(([name, value]) => <div key={name}>
          <dt>{name.replaceAll('_', ' ')}</dt><dd>{value ?? 'Unavailable'}</dd>
        </div>)}</dl>
        {analytics.tools.map(row => <p key={row.status}>Tool {row.status} · {row.total}</p>)}
        <p>Estimated AI cost unavailable</p>
      </>}
    </section>
  </>
}

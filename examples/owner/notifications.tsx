import { useEffect, useState } from 'react'

type Request = <T>(path: string, method?: string, data?: object) => Promise<T>
type Rules = {
  timezone: string; briefing_at: string; briefing: boolean; low_stock: boolean
  overdue_pickups: boolean; open_escalations: boolean; pickup_delay_minutes: number
  escalation_delay_hours: number; capture_email: boolean
}
type Config = { revision: number; settings: Rules }
type Sales = { availability: string; note: string; rows: { mode: string; currency: string; orders: number; total_minor: number }[] }
type Content = {
  title: string; source: string; timezone?: string; checked_at?: string
  sku?: string; available?: number; threshold?: number; reference?: string; mode?: string
  scheduled_at?: string; status?: string; open_escalations?: number; sales?: Sales
  low_stock?: { sku: string; available_quantity: number }[] | null
  pickups_next_24_hours?: { reference: string; mode: string; scheduled_at: string }[] | null
}
type Notification = { id: string; kind: string; content: Content; created_at: string; delivery: string; acknowledged_at?: string }
const switches = {
  briefing: 'Daily briefing', low_stock: 'Low-stock alerts', overdue_pickups: 'Overdue ready pickups',
  open_escalations: 'Unresolved escalation alerts', capture_email: 'Capture a local email copy',
} as const

export function OwnerNotifications({ path, request }: { path: string; request: Request }) {
  const [config, setConfig] = useState<Config>()
  const [notices, setNotices] = useState<Notification[]>([])
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setStatus('')
    try { await action() } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  async function refresh(position: number) {
    setNotices(await request<Notification[]>(path + '/notifications?offset=' + position))
    setOffset(position)
  }

  useEffect(() => { void run(async () => {
    setConfig(await request<Config>(path + '/automation-rules'))
    await refresh(0)
  }) }, [path])

  function change<K extends keyof Rules>(key: K, value: Rules[K]) {
    setConfig(previous => previous && { ...previous, settings: { ...previous.settings, [key]: value } })
  }

  return <section aria-label="Owner notifications" id="owner-notifications">
    <h2>Owner notifications</h2>
    {error && <p role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}
    {config && <form onSubmit={event => { event.preventDefault(); void run(async () => {
      setConfig(await request<Config>(path + '/automation-rules', 'PUT', config))
      setStatus('Notification settings saved.')
    }) }}>
      <h3>Rules and delivery</h3>
      {(Object.keys(switches) as (keyof typeof switches)[]).map(key =>
        <label key={key}><input type="checkbox" checked={config.settings[key]} onChange={event => change(key, event.target.checked)} /> {switches[key]}</label>)}
      <label>Briefing timezone<input required value={config.settings.timezone} onChange={event => change('timezone', event.target.value)} /></label>
      <label>Briefing time<input type="time" required value={config.settings.briefing_at} onChange={event => change('briefing_at', event.target.value)} /></label>
      <label>Pickup delay in minutes<input type="number" min={15} max={1440} required value={config.settings.pickup_delay_minutes} onChange={event => change('pickup_delay_minutes', Number(event.target.value))} /></label>
      <label>Escalation delay in hours<input type="number" min={1} max={720} required value={config.settings.escalation_delay_hours} onChange={event => change('escalation_delay_hours', Number(event.target.value))} /></label>
      <div className="actions">
        <button disabled={busy}>Save notification settings</button>
        <button type="button" disabled={busy || !config.revision} onClick={() => void run(async () => {
          await request(path + '/automation/briefing/test', 'POST')
          setStatus('Test briefing queued. Refresh the inbox after the worker runs.')
        })}>Queue test briefing</button>
      </div>
    </form>}
    <div className="actions">
      <button disabled={busy} onClick={() => void run(() => refresh(0))}>Refresh inbox</button>
      <button disabled={busy || offset === 0} onClick={() => void run(() => refresh(Math.max(0, offset - 20)))}>Previous notifications</button>
      <button disabled={busy || notices.length < 20} onClick={() => void run(() => refresh(offset + 20))}>Older notifications</button>
    </div>
    {!notices.length && <p>No notifications on this page.</p>}
    {notices.map(notice => <article key={notice.id}>
      <h3>{notice.content.title}</h3>
      <p>{notice.content.source} · {new Date(notice.created_at).toLocaleString()} · Delivery {notice.delivery.replaceAll('_', ' ')}</p>
      <NoticeContent content={notice.content} />
      {notice.acknowledged_at ? <p>Acknowledged {new Date(notice.acknowledged_at).toLocaleString()}</p> :
        <button disabled={busy} onClick={() => void run(async () => {
          await request(path + '/notifications/' + notice.id + '/acknowledge', 'POST')
          await refresh(offset)
        })}>Acknowledge</button>}
    </article>)}
  </section>
}

function NoticeContent({ content }: { content: Content }) {
  const sales = content.sales
  return <>
    {content.sku && <p>{content.sku}: {content.available} available, threshold {content.threshold}.</p>}
    {content.reference && <p>{content.reference} · {content.status || content.mode} {content.scheduled_at}</p>}
    {sales && <>
      <p>{content.mode} · {content.timezone} · Checked {content.checked_at}</p>
      <h4>Prior-day recorded sales</h4>
      {sales.availability === 'unavailable' ? <p>Unavailable.</p> : <ul>{sales.rows.map(row =>
        <li key={row.mode + row.currency}>{row.mode.replaceAll('_', ' ')} · {row.orders} orders · {(row.total_minor / 100).toFixed(2)} {row.currency}</li>)}</ul>}
      <h4>Upcoming pickups</h4>
      {content.pickups_next_24_hours === null ? <p>Unavailable.</p> : <ul>{content.pickups_next_24_hours?.map(row =>
        <li key={row.reference}>{row.reference} · {row.mode} · {row.scheduled_at}</li>)}</ul>}
      {!content.pickups_next_24_hours?.length && content.pickups_next_24_hours !== null && <p>No scheduled pickups in the next 24 hours.</p>}
      <h4>Low stock</h4>
      {content.low_stock === null ? <p>Unavailable.</p> : <ul>{content.low_stock?.map(row =>
        <li key={row.sku}>{row.sku} · {row.available_quantity} available</li>)}</ul>}
      <p>Open escalations: {content.open_escalations}</p>
    </>}
  </>
}

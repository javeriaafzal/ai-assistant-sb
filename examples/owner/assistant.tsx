import { useEffect, useState } from 'react'

type Request = <T>(path: string, method?: string, data?: object) => Promise<T>
type Value = string | number | null
type Card = {
  title: string; source: string; mode: string; freshness: string; timezone: string
  availability: 'known' | 'unavailable'
  period?: { from: string; through_exclusive: string }; rows: Record<string, Value>[]; note: string
}
type Reply = { text: string; cards?: Card[]; proposal_id?: string | null }
type Proposal = { id: string; payload: { kind: string; target: string; value: string | number }; before_value: Value; status: string; reason: string; expires_at: string; decided_at?: string; approver?: string }
type Message = { role: 'owner' | 'assistant'; body: Reply }
type Thread = { id: string; created_at: string }
type Index = { business: string; mode: string; timezone: string; conversations: Thread[] }
const prompts = ['What should I focus on today?', "What were yesterday's sales?", 'Which products sold the most?', 'What is low on stock?']

function rowValue(key: string, value: Value, row: Record<string, Value>) {
  if (value === null) return 'Unavailable'
  if (typeof value === 'number' && key.endsWith('_minor') && typeof row.currency === 'string')
    return new Intl.NumberFormat('en-CA', { style: 'currency', currency: row.currency }).format(value / 100) + ' ' + row.currency
  return String(value).replaceAll('_', ' ')
}

export function BusinessAssistant({ path, request, openReports }: { path: string; request: Request; openReports: (target: string) => void }) {
  const base = path + '/assistant/conversations'
  const [proposals, setProposals] = useState<Proposal[]>([])
  const proposalPath = path + '/proposals'
  const [index, setIndex] = useState<Index>()
  const [id, setId] = useState('')
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function task(action: () => Promise<void>) {
    setBusy(true); setError('')
    try { await action() } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  async function openThread(identifier: string) {
    const history = identifier ? await request<Message[]>(base + '/' + identifier) : []
    setId(identifier); setMessages(history)
  }

  async function reload() {
    const data = await request<Index>(base)
    setIndex(data)
    await openThread(data.conversations[0]?.id ?? '')
    setProposals(await request<Proposal[]>(proposalPath))
  }

  useEffect(() => { void task(reload) }, [base])

  async function ask(text: string) {
    const value = text.trim()
    if (!value || busy) return
    await task(async () => {
      let thread = id
      if (!thread) {
        thread = (await request<{ id: string }>(base, 'POST')).id
        setId(thread)
        setIndex(await request<Index>(base))
      }
      const reply = await request<Reply>(base + '/' + thread + '/messages', 'POST', { message: value })
      setMessages(previous => [...previous, { role: 'owner', body: { text: value } }, { role: 'assistant', body: reply }])
      setQuestion('')
      if (reply.proposal_id) setProposals(await request<Proposal[]>(proposalPath))
    })
  }

  return <section id="business-assistant" aria-label="Business Assistant">
    <h2>Business Assistant</h2>
    {index && <p>{index.business} · {index.mode === 'local' ? 'Simulated and test records' : 'Shopify test'} · {index.timezone}</p>}
    {error && <p role="alert">{error}</p>}
    {busy && <p role="status">Loading business records…</p>}
    <div className="actions">
      <button disabled={busy} onClick={() => void task(async () => {
        const created = await request<{ id: string }>(base, 'POST')
        setIndex(await request<Index>(base)); await openThread(created.id)
      })}>New conversation</button>
      <button disabled={busy || !id} onClick={() => void task(async () => {
        await request(base + '/' + id + '/archive', 'POST')
        await reload()
      })}>Archive conversation</button>
    </div>
    <label>Conversation<select aria-label="Business conversation" value={id} disabled={busy}
      onChange={event => { const selected = event.target.value; void task(() => openThread(selected)) }}>
      <option value="">Select a conversation</option>
      {index?.conversations.map((thread, i) =>
        <option value={thread.id} key={thread.id}>{new Date(thread.created_at).toLocaleString()} · {i + 1}</option>)}
    </select></label>
    <div className="actions">{prompts.map(prompt => <button disabled={busy} key={prompt} onClick={() => void ask(prompt)}>{prompt}</button>)}</div>
    <div className="business-chat" aria-live="polite" aria-label="Owner conversation history">
      {messages.map((message, index) => <article key={index}>
        <strong>{message.role === 'owner' ? 'You' : 'Business Assistant'}</strong>
        <p>{message.body.text}</p>
        {message.body.proposal_id && <a href={"#proposal-" + message.body.proposal_id}>Review proposal</a>}
        {message.body.cards?.map((card, sequence) => <section aria-label={card.title} key={sequence}>
          <h3>{card.title}</h3>
          <p>{card.mode === 'local' ? 'Local business records' : 'Shopify test'} · Checked {card.freshness} · {card.timezone}</p>
          {card.period && <p>From {card.period.from} to {card.period.through_exclusive} (exclusive)</p>}
          {card.note && <p>{card.note}</p>}
          {card.source === 'analytics' && <button className="secondary" type="button" onClick={() => openReports('owner-analytics')}>Open owner analytics</button>}
          {card.source === 'support_requests' && <button className="secondary" type="button" onClick={() => openReports('owner-inbox')}>Open support inbox</button>}
          {card.availability === 'unavailable' ? <p>Source unavailable.</p> : !card.rows.length ? <p>No matching records.</p> :
            card.rows.map((row, rowIndex) => <dl className="business-record" key={rowIndex}>
              {Object.entries(row).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt>
                <dd>{rowValue(key, value, row)}</dd></div>)}
            </dl>)}
        </section>)}
      </article>)}
    </div>
    <form onSubmit={event => { event.preventDefault(); void ask(question) }}>
      <label>Business question<textarea maxLength={1200} value={question} onChange={event => setQuestion(event.target.value)} /></label>
      <button disabled={busy || !question.trim()}>Ask about this business</button>
    </form>
    <section aria-label="Action proposals">
      <h3>Action proposals</h3>
      <p>To propose a stock correction, ask “Set available stock for SKU to 5”.</p>
      {proposals.map(proposal => <article key={proposal.id} id={'proposal-' + proposal.id}>
        <h4>{proposal.payload.kind} · {proposal.payload.target}</h4>
        <p>{proposal.reason}</p>
        <p>Before {String(proposal.before_value ?? 'Untracked')} → after {proposal.payload.value}</p>
        <p>{proposal.status} · expires {new Date(proposal.expires_at).toLocaleString()}</p>
        {proposal.decided_at && <p>Decision recorded {new Date(proposal.decided_at).toLocaleString()}</p>}
        {proposal.status === 'pending' && <div className="actions">
          {(['approve', 'reject'] as const).map(choice =>
            <button key={choice} disabled={busy} onClick={() => void task(async () => {
              await request(proposalPath + '/' + proposal.id + '/' + choice, 'POST')
              setProposals(await request<Proposal[]>(proposalPath))
            })}>{choice === 'approve' ? 'Approve exact change' : 'Reject proposal'}</button>)}
        </div>}
      </article>)}
    </section>
  </section>
}

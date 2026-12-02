import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Commerce, type CommerceRequest, type Quote } from './commerce'
import { ShopifyShopping } from './shopify'
import { Support } from './support'
import './style.css'

type Config = { name: string; agent_name: string; brand_color: string; welcome: string; allowed_origins: string[]; suggested_questions: string[]; commerce_enabled?: boolean; shopify_test?: boolean; stripe_test?: boolean; support_enabled?: boolean; contact?: string; position?: string }
type Product = { id: string; name: string; price_minor: number; currency: string; url: string }
type Turn = { role: 'user' | 'assistant'; message: string; product_cards?: Product[]; sources?: string[]; checkout_quote?: Quote | null }
const api = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
const business = new URLSearchParams(location.search).get('business') ?? ''

async function request<T>(path: string, token?: string, body?: object, method?: string, key?: string): Promise<T> {
  const headers: Record<string, string> = {}
  if (token) {
    headers.Authorization = `Bearer ${token}`
    headers['X-Business'] = business
  }
  if (key) headers['Idempotency-Key'] = key
  if (body) headers['Content-Type'] = 'application/json'
  const result = await fetch(api + path, {
    method: method ?? (body ? 'POST' : 'GET'), headers,
    body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(23000),
  })
  if (!result.ok) {
    const failure = await result.json().catch(() => ({}))
    throw Object.assign(new Error(failure.message || 'The assistant is unavailable. Please try again.'), { status: result.status })
  }
  return result.json()
}

function safeLink(value: string, origins: string[]) {
  try {
    const url = new URL(value)
    if (['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && origins.includes(url.origin)) return url.href
  } catch { return undefined }
}

function Widget() {
  const [open, setOpen] = useState(false)
  const [shopping, setShopping] = useState(false)
  const [supporting, setSupporting] = useState(false)
  const [quote, setQuote] = useState<Quote | null>(null)
  const sessionRequest = useRef<Promise<string> | null>(null)
  const sendRetry = useRef<{ message: string; id: string } | null>(null)
  const [config, setConfig] = useState<Config>()
  const [parentOrigin, setParentOrigin] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [draft, setDraft] = useState('')
  const [problem, setProblem] = useState('')
  const [pending, setPending] = useState(false)
  const token = useRef('')
  const inFlight = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const launch = useRef<HTMLButtonElement>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(business) || window.parent === window) return
    let alive = true
    let listener: ((event: MessageEvent) => void) | undefined
    request<Config>(`/v1/businesses/${business}/widget-config`).then(data => {
      if (!alive) return
      setConfig(data)
      listener = event => {
        if (event.source !== window.parent || !data.allowed_origins.includes(event.origin) ||
            event.data?.type !== 'assistant:initialize') return
        setParentOrigin(event.origin)
        window.removeEventListener('message', listener!)
      }
      window.addEventListener('message', listener)
      for (const origin of data.allowed_origins) window.parent.postMessage({ type: 'assistant:ready' }, origin)
    }).catch(() => setProblem('The assistant could not load. Refresh the page to try again.'))
    return () => {
      alive = false
      if (listener) window.removeEventListener('message', listener)
    }
  }, [])

  const storageKey = `assistant:${business}:${parentOrigin}`
  function save(value: string) {
    token.current = value
    try { sessionStorage.setItem(storageKey, value) } catch { /* Session stays in memory. */ }
  }

  useEffect(() => {
    if (!parentOrigin) return
    try { token.current = sessionStorage.getItem(storageKey) ?? '' } catch { /* Storage can be unavailable in an iframe. */ }
    if (token.current) request<Turn[]>('/v1/chat/history', token.current).then(setTurns).catch(error => {
      if (error.status === 401) save('')
    })
  }, [parentOrigin])

  useEffect(() => {
    if (!parentOrigin) return
    window.parent.postMessage({ type: 'assistant:resize', open, position: config?.position }, parentOrigin)
    if (open) input.current?.focus()
  }, [open, parentOrigin])

  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [turns, pending])

  function close() {
    setOpen(false)
    requestAnimationFrame(() => launch.current?.focus())
  }

  async function ensureSession() {
    if (token.current) return token.current
    if (!sessionRequest.current) {
      sessionRequest.current = request<{ token: string }>('/v1/sessions', undefined,
        { public_id: business, embed_origin: parentOrigin }).then(session => {
          save(session.token)
          return session.token
        }).finally(() => { sessionRequest.current = null })
    }
    return sessionRequest.current
  }

  const shopRequest: CommerceRequest = async (path, body, method, key) => {
    try {
      return await request(path, await ensureSession(), body, method, key)
    } catch (error) {
      if ((error as { status?: number }).status === 401) {
        save('')
        setTurns([])
        setQuote(null)
        setShopping(false)
      }
      throw error
    }
  }

  async function send(message: string) {
    message = message.trim()
    if (!message || !parentOrigin || inFlight.current) return
    inFlight.current = true
    setPending(true)
    setDraft(message)
    setProblem('')
    try {
      if (sendRetry.current?.message !== message) sendRetry.current = { message, id: crypto.randomUUID() }
      const reply = await request<Turn>('/v1/chat', await ensureSession(), { message, turn_id: sendRetry.current.id })
      sendRetry.current = null
      if (reply.checkout_quote && config?.commerce_enabled) {
        setQuote(reply.checkout_quote)
        setShopping(true)
      }
      setTurns(previous => [...previous, { role: 'user', message }, { ...reply, role: 'assistant' }])
      setDraft('')
    } catch (error) {
      const failure = error as Error & {status?: number}
      if (failure.status === 401) {
        save('')
        setTurns([])
      }
      setProblem(failure.name === 'TimeoutError' ? 'The assistant took too long. Please try again.' : failure.message)
    } finally {
      inFlight.current = false
      setPending(false)
      requestAnimationFrame(() => input.current?.focus())
    }
  }

  if (!open) return <button ref={launch} className="launcher" disabled={!parentOrigin} onClick={() => setOpen(true)}>
    {problem ? 'Chat unavailable' : 'Chat with us'}
  </button>

  return <section className="panel flex flex-col" aria-label={config?.agent_name} onKeyDown={event => {
    if (event.key === 'Escape') close()
  }}>
    <header style={{ borderTopColor: config?.brand_color }}>
      <div><strong>{config?.agent_name}</strong><small>AI assistant · {config?.name}</small></div>
      <button type="button" aria-label="Close chat" onClick={close}>×</button>
    </header>
    {(config?.commerce_enabled || config?.shopify_test || config?.support_enabled) && <nav className="commerce-nav" aria-label="Assistant panels">
      <button type="button" aria-pressed={!shopping && !supporting} onClick={() => { setShopping(false); setSupporting(false); setQuote(null) }}>Chat</button>
      {(config?.commerce_enabled || config?.shopify_test) && <button type="button" aria-pressed={shopping} disabled={pending} onClick={() => { setSupporting(false); setShopping(true) }}>Shopping</button>}
      {config?.support_enabled && <button type="button" aria-pressed={supporting} disabled={pending} onClick={() => { setShopping(false); setSupporting(true) }}>Support</button>}
    </nav>}
    {supporting ? <Support api={shopRequest} contact={config?.contact} /> : shopping ? (config?.shopify_test ? <ShopifyShopping api={shopRequest} /> : <Commerce api={shopRequest} initialQuote={quote} stripeEnabled={config?.stripe_test} />) : <>
    <div className="messages" role="log" aria-label="Conversation" aria-live="polite">
      <p className="bubble">{config?.welcome}</p>
      {turns.map((turn, index) => <article key={index} aria-label={turn.role === 'user' ? 'Your message' : 'Assistant reply'}>
        <p className={`bubble ${turn.role === 'user' ? 'customer' : ''}`}>{turn.message}</p>
        {turn.product_cards?.map(product => {
          const link = safeLink(product.url, config?.allowed_origins ?? [])
          return <div className="card" key={product.id}>
            {link ? <a href={link} target="_blank" rel="noopener noreferrer">{product.name}</a> : <strong>{product.name}</strong>}
            <span>{new Intl.NumberFormat('en-CA', { style: 'currency', currency: product.currency }).format(product.price_minor / 100)} CAD</span>
          </div>
        })}
        {!!turn.sources?.length && <small className="sources">Sources · {turn.sources.join(' · ')}</small>}
      </article>)}
      {pending && <p role="status" className="bubble">Looking that up…</p>}
      <div ref={end} />
    </div>
    {!turns.length && !pending && <div className="suggestions">{config?.suggested_questions.map(question =>
      <button key={question} onClick={() => void send(question)}>{question}</button>)}</div>}
    {problem && <div className="failure" role="alert">{problem} <button onClick={() => void send(draft)}>Retry</button></div>}
    <div className="compose flex">
      <input ref={input} aria-label="Message" placeholder="Ask a question…" maxLength={1200} value={draft}
        onChange={event => setDraft(event.target.value)} readOnly={pending}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
            event.preventDefault()
            void send(draft)
          }
        }} />
      <button type="button" disabled={pending || !draft.trim()} onClick={() => void send(draft)}>Send</button>
    </div>
    </>}
  </section>
}

createRoot(document.getElementById('root')!).render(<Widget />)

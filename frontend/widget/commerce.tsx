import { useEffect, useRef, useState } from 'react'

type Option = { key: string; label: string; kind: 'choice' | 'text'; choices: Record<string, number>; max_length: number | null; surcharge_minor: number; required: boolean }
type Offer = { product: { id: string; name: string; price_minor: number }; inventory: { available_quantity: number }; options: Option[] }
type Item = { id: string; sku: string; name: string; quantity: number; options: Record<string, string>; line_minor: number | null }
type Cart = { version: number; items: Item[]; pickup_slot_id: string | null; subtotal_minor: number; tax_minor: number; fee_minor: number; total_minor: number | null }
type PickupTime = { starts_at: string; ends_at: string }
type Slot = PickupTime & { id: string }
export type Quote = { id: string; cart: Cart; pickup: PickupTime; expires_at: string }
type Receipt = { id: string; reference: string; status: 'confirmed_simulated'; cart: Cart; pickup: PickupTime }
type TestAttempt = { id: string; status: string; checkout_url: string | null; receipt: { reference: string } | null }
export type CommerceRequest = <T>(path: string, body?: object, method?: string, key?: string) => Promise<T>

const money = (minor: number | null) => minor === null ? 'Unavailable' : '$' + (minor / 100).toFixed(2) + ' CAD'
const pickupLabel = ({ starts_at }: PickupTime) => {
  const local = starts_at.replace('T', ' ').slice(0, 16)
  return local + ' (business time)'
}

function Price({ cart }: { cart: Cart }) {
  return <dl className="commerce-price">
    <div><dt>Subtotal</dt><dd>{money(cart.subtotal_minor)}</dd></div>
    <div><dt>Demo tax</dt><dd>{money(cart.tax_minor)}</dd></div>
    <div><dt>Demo fee</dt><dd>{money(cart.fee_minor)}</dd></div>
    <div><dt>Total</dt><dd>{money(cart.total_minor)}</dd></div>
  </dl>
}

function Options({ rules, values, set }: { rules: Option[]; values: Record<string, string>; set: (key: string, value: string) => void }) {
  return <>{rules.map(rule => <label key={rule.key}>{rule.label}{rule.required ? ' (required)' : ''}
    {rule.kind === 'choice' ? <select aria-label={rule.label + (rule.required ? ' (required)' : '')} value={values[rule.key] ?? ''} onChange={e => set(rule.key, e.target.value)}>
      <option value="">Select {rule.label.toLowerCase()}</option>
      {Object.entries(rule.choices).map(([name, price]) => <option key={name} value={name}>{name}{price ? ' + ' + money(price) : ''}</option>)}
    </select> : <input aria-label={rule.label + (rule.required ? ' (required)' : '')} maxLength={rule.max_length ?? undefined} value={values[rule.key] ?? ''} onChange={e => set(rule.key, e.target.value)} />}
    {rule.kind === 'text' && rule.surcharge_minor > 0 && <small>+ {money(rule.surcharge_minor)} per item when added</small>}
  </label>)}</>
}

export function Commerce({ api, initialQuote, stripeEnabled }: { api: CommerceRequest; initialQuote?: Quote | null; stripeEnabled?: boolean }) {
  const [offers, setOffers] = useState<Offer[]>([])
  const [cart, setCart] = useState<Cart>()
  const [slots, setSlots] = useState<Slot[]>([])
  const [orders, setOrders] = useState<Receipt[]>([])
  const [attempts, setAttempts] = useState<TestAttempt[]>([])
  const [receipt, setReceipt] = useState<Receipt>()
  const [quote, setQuote] = useState<Quote | null>(initialQuote ?? null)
  const [selected, setSelected] = useState('')
  const [item, setItem] = useState<Item>()
  const [quantity, setQuantity] = useState('1')
  const [options, setOptions] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const retry = useRef<{ fingerprint: string; id: string } | null>(null)
  const confirmation = useRef<{ quote: string; key: string } | null>(null)
  const offer = offers.find(entry => entry.product.id === selected)
  const missing = offer?.options.some(rule => rule.required && !options[rule.key])
  const validQuantity = /^\d+$/.test(quantity) && Number(quantity) >= 1 && Number(quantity) <= 99

  async function refresh() {
    setCart(await api<Cart>('/v1/cart'))
    setOffers(await api<Offer[]>('/v1/commerce/products'))
    setSlots(await api<Slot[]>('/v1/pickup-slots'))
    setOrders(await api<Receipt[]>('/v1/orders'))
    if (stripeEnabled) setAttempts(await api<TestAttempt[]>('/v1/checkout/test-attempts'))
  }

  async function run(action: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setProblem('')
    try { await action() }
    catch (error) {
      const failure = error as Error & { status?: number }
      setProblem(failure.message)
      if (failure.status === 409) {
        setQuote(null)
        try { await refresh() } catch { /* The explicit refresh remains available. */ }
      }
    } finally {
      setBusy(false)
      running.current = false
    }
  }

  useEffect(() => { void run(refresh) }, [])

  function pick(sku: string, existing?: Item) {
    setSelected(sku)
    setItem(existing)
    setOptions(existing?.options ?? {})
    setQuantity(String(existing?.quantity ?? 1))
  }

  function change(path: string, method: string, fields: object = {}) {
    if (!cart) return
    const body = { ...fields, expected_version: cart.version }
    const fingerprint = JSON.stringify([path, method, body])
    if (retry.current?.fingerprint !== fingerprint) retry.current = { fingerprint, id: crypto.randomUUID() }
    const mutation_id = retry.current.id
    void run(async () => {
      setCart(await api<Cart>(path, { ...body, mutation_id }, method))
      retry.current = null
      setQuote(null)
      if (item && (method === 'PATCH' || method === 'DELETE')) pick('')
    })
  }

  function confirm(current: Quote) {
    if (confirmation.current?.quote !== current.id) {
      const storage = 'assistant:confirm:' + current.id
      let key: string = crypto.randomUUID()
      try {
        key = sessionStorage.getItem(storage) ?? key
        sessionStorage.setItem(storage, key)
      } catch { /* Retry remains available while this panel is open. */ }
      confirmation.current = { quote: current.id, key }
    }
    const key = confirmation.current.key
    void run(async () => {
      setReceipt(await api<Receipt>('/v1/checkout/confirm', { quote_id: current.id }, 'POST', key))
      setQuote(null)
      await refresh()
    })
  }

  function startStripe(current: Quote) {
    const storage = 'assistant:stripe:' + current.id
    let key: string = crypto.randomUUID()
    try {
      key = sessionStorage.getItem(storage) ?? key
      sessionStorage.setItem(storage, key)
    } catch { /* The attempt still has server-side protection. */ }
    void run(async () => {
      const attempt = await api<TestAttempt>('/v1/checkout/start', { quote_id: current.id }, 'POST', key)
      setAttempts(previous => [attempt, ...previous.filter(item => item.id !== attempt.id)])
      setQuote(null)
      await refresh()
    })
  }

  const selection = { quantity: Number(quantity), options: Object.fromEntries(Object.entries(options).filter(([, value]) => value.trim())) }
  return <div className="messages commerce" aria-label="Shopping">
    <button type="button" disabled={busy} onClick={() => void run(refresh)}>Refresh shopping</button>
    {busy && <small role="status">Updating shopping…</small>}
    {problem && <p role="alert">{problem}</p>}
    {receipt && <section aria-label="Demo receipt"><h3>Simulated order confirmed</h3>
      <p>{receipt.reference}</p><p>Pickup {pickupLabel(receipt.pickup)}</p>
      <ul>{receipt.cart.items.map(line => <li key={line.id}>{line.quantity} × {line.name} {Object.values(line.options).join(', ')}</li>)}</ul>
      <Price cart={receipt.cart} />
    </section>}
    <section aria-label="Product options">
      <h3>Choose a product</h3>
      <label>Product<select aria-label="Product" value={selected} disabled={busy} onChange={e => pick(e.target.value)}>
        <option value="">Select a product</option>
        {offers.map(({ product, inventory }) => <option key={product.id} value={product.id} disabled={!inventory.available_quantity}>
          {product.name} · {money(product.price_minor)} · {inventory.available_quantity} in stock
        </option>)}
      </select></label>
      {offer && <><fieldset disabled={busy}>
        <Options rules={offer.options} values={options} set={(key, value) => setOptions(prev => ({ ...prev, [key]: value }))} />
        <label>Quantity<input type="number" min={1} max={99} value={quantity} onChange={e => setQuantity(e.target.value)} /></label>
      </fieldset>
      <button type="button" disabled={busy || !cart || !!missing || !validQuantity} onClick={() => item
        ? change('/v1/cart/items/' + item.id, 'PATCH', selection)
        : change('/v1/cart/items', 'POST', { ...selection, sku: selected })}>{item ? 'Update cart item' : 'Add to cart'}</button></>}
    </section>
    {cart && <section aria-label="Cart"><h3>Cart</h3>
      {!cart.items.length && <p>Your cart is empty.</p>}
      {cart.items.map(line => <div className="commerce-line" key={line.id}>
        <div>{line.quantity} × {line.name} · {money(line.line_minor)}</div>
        {Object.keys(line.options).length > 0 && <small>{Object.values(line.options).join(', ')}</small>}
        <button type="button" aria-label={'Edit ' + line.name} disabled={busy || !offers.some(o => o.product.id === line.sku)} onClick={() => pick(line.sku, line)}>Edit</button>
        <button type="button" aria-label={'Remove ' + line.name} disabled={busy} onClick={() => change('/v1/cart/items/' + line.id, 'DELETE')}>Remove</button>
      </div>)}
      <Price cart={cart} />
      <label>Pickup<select aria-label="Pickup" disabled={busy || !cart.items.length} value={cart.pickup_slot_id ?? ''} onChange={e => {
        if (e.target.value) change('/v1/cart/pickup', 'PUT', { slot_id: e.target.value })
      }}>
        <option value="">Choose a pickup time</option>
        {slots.map(slot => <option key={slot.id} value={slot.id}>{pickupLabel(slot)}</option>)}
      </select></label>
      <button type="button" disabled={busy || !cart.items.length || !cart.pickup_slot_id || cart.total_minor === null}
        onClick={() => void run(async () => setQuote(await api<Quote>('/v1/checkout/prepare', { expected_version: cart.version })))}>Review checkout</button>
    </section>}
    {quote && <section aria-label="Checkout review"><h3>Review demo order</h3>
      <p>Pickup {pickupLabel(quote.pickup)}</p>
      <p>Quote expires at {new Date(quote.expires_at).toLocaleTimeString()}.</p>
      <ul>{quote.cart.items.map(line => <li key={line.id}>{line.quantity} × {line.name} · {money(line.line_minor)} {Object.values(line.options).join(', ')}</li>)}</ul>
      <Price cart={quote.cart} />
      <p>This is a simulated order.</p>
      <button type="button" disabled={busy} onClick={() => confirm(quote)}>Confirm demo order</button>
      {stripeEnabled && <button type="button" disabled={busy} onClick={() => startStripe(quote)}>Start Stripe test checkout</button>}
      <button type="button" disabled={busy} onClick={() => setQuote(null)}>Back to cart</button>
    </section>}
    {stripeEnabled && <section aria-label="Stripe test attempts"><h3>Stripe test checkouts</h3>
      {attempts.map(attempt => <div key={attempt.id}>
        <p>{attempt.status.replaceAll('_', ' ')} {attempt.receipt?.reference}</p>
        {attempt.status === 'payment_pending' && attempt.checkout_url &&
          <a href={attempt.checkout_url} target="_blank" rel="noopener noreferrer">Open Stripe test checkout</a>}
        <button disabled={busy} type="button" onClick={() => void run(async () => {
          const result = await api<TestAttempt>('/v1/checkout/' + attempt.id + '/reconcile', undefined, 'POST')
          setAttempts(previous => previous.map(item => item.id === result.id ? result : item))
        })}>Check test payment status</button>
      </div>)}
    </section>}
    <section aria-label="Order history"><h3>Demo order history</h3>
      {!orders.length && <p>No demo orders yet.</p>}
      {orders.map(order => <button type="button" key={order.id} disabled={busy}
        onClick={() => void run(async () => setReceipt(await api<Receipt>('/v1/orders/' + order.id)))}>
        {order.reference} · Confirmed
      </button>)}
    </section>
  </div>
}

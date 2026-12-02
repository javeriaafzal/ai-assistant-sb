import { useEffect, useState } from 'react'
import type { CommerceRequest } from './commerce'

type Offer = { variant_id: string; name: string; available: boolean; price_minor: number; currency: string }
type Cart = { id: string; total_minor: number; total_quantity: number; currency: string }
const amount = (minor: number) => '$' + (minor / 100).toFixed(2) + ' CAD'

export function ShopifyShopping({ api }: { api: CommerceRequest }) {
  const [offers, setOffers] = useState<Offer[]>([])
  const [query, setQuery] = useState('')
  const [quantities, setQuantities] = useState<Record<string, number>>({})
  const [checkout, setCheckout] = useState('')
  const [cart, setCart] = useState<Cart>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [operation, setOperation] = useState('')
  async function run(action: () => Promise<void>) {
    setPending(true); setError('')
    try { await action() } catch (failure) { setError((failure as Error).message) }
    finally { setPending(false) }
  }
  const search = () => run(async () => {
    setOffers(await api<Offer[]>('/v1/shopify-test/products?query=' + encodeURIComponent(query)))
  })
  useEffect(() => { void search() }, [])
  const lines = Object.entries(quantities).filter(([, quantity]) => quantity > 0)
    .map(([merchandise_id, quantity]) => ({ merchandise_id, quantity }))
  return <div className="messages commerce" aria-label="Shopify test shopping">
    <h2>Shopify test store</h2>
    {error && <p role="alert">{error}</p>}
    <label>Find products<input value={query} maxLength={100} onChange={e => setQuery(e.target.value)} /></label>
    <button type="button" disabled={pending} onClick={() => void search()}>Search products</button>
    {offers.map(offer => <label key={offer.variant_id}>{offer.name} · {amount(offer.price_minor)}
      <input type="number" min={0} max={99} disabled={!offer.available || pending} value={quantities[offer.variant_id] ?? 0}
        onChange={e => {
          setCart(undefined); setCheckout(''); setOperation('')
          setQuantities(previous => ({ ...previous, [offer.variant_id]: e.target.valueAsNumber || 0 }))
        }} />
    </label>)}
    <button type="button" disabled={pending || !lines.length || lines.some(line => !Number.isInteger(line.quantity) || line.quantity > 99)}
      onClick={() => {
        const operation_id = operation || crypto.randomUUID()
        setOperation(operation_id)
        void run(async () => {
          setCart(await api<Cart>('/v1/shopify-test/carts', { operation_id, lines }))
          setCheckout('')
        })
      }}>Review Shopify cart</button>
    {cart && <section>
      <p>{cart.total_quantity} items · Estimated total {amount(cart.total_minor)}</p>
      <button type="button" disabled={pending} onClick={() => void run(async () => {
        const handoff = await api<{ checkout_url: string }>('/v1/shopify-test/carts/' + cart.id + '/checkout', undefined, 'POST')
        const url = new URL(handoff.checkout_url)
        if (url.protocol !== 'https:' || !url.hostname.endsWith('.myshopify.com')) throw new Error('Checkout link is unavailable.')
        setCheckout(url.href)
      })}>Prepare Shopify test checkout</button>
      {checkout && <a href={checkout} target="_blank" rel="noopener noreferrer">Open Shopify test checkout</a>}
    </section>}
    <p>Shopify manages checkout for this test store.</p>
  </div>
}

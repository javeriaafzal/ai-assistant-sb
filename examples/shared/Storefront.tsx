import { useEffect, useState } from 'react'
import './storefront.css'

type Business = {name: string; hours: string; contact: string}
type Product = {id: string; name: string; category: string; price_minor: number; currency: string; attributes: Record<string, string | number | boolean>}

async function api(path: string, init?: RequestInit) {
  const response = await fetch('/api' + path, init)
  if (!response.ok) throw new Error('Storefront information is temporarily unavailable.')
  return response.json()
}

export function Storefront({ business, heading, description, section }: {
  business: string; heading: string; description: string; section: string
}) {
  const [info, setInfo] = useState<Business>()
  const [products, setProducts] = useState<Product[]>([])
  const [problem, setProblem] = useState('')

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const config: Business = await api(`/v1/businesses/${business}/widget-config`)
        if (active) setInfo(config)
        const { token } = await api('/v1/sessions', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ public_id: business, embed_origin: location.origin }),
        })
        const catalogue: Product[] = await api('/v1/products', {
          headers: { Authorization: `Bearer ${token}`, 'X-Business': business },
        })
        if (active) setProducts(catalogue)
      } catch (error) {
        if (active) setProblem((error as Error).message)
      }
    }
    void load()
    return () => { active = false }
  }, [business])

  return <>
    <header className="nav"><a href="#top">{info?.name ?? heading}</a><nav aria-label="Main navigation">
      <a href="#catalogue">{section}</a><a href="#visit">Hours &amp; contact</a>
    </nav></header>
    <main id="top">
      <section className="hero">
        <h1>{heading}</h1><p>{description}</p><a href="#catalogue">Browse {section.toLowerCase()}</a>
      </section>
      <section id="catalogue" className="catalogue">
        <h2>{section}</h2>
        {problem && <p role="alert">{problem}</p>}
        {!problem && products.length === 0 && <p role="status">Loading the catalogue…</p>}
        <div className="grid">{products.map(product => <article key={product.id} id={product.id}>
          <p className="category">{product.category}</p><h3>{product.name}</h3>
          <p className="price">{new Intl.NumberFormat('en-CA', { style: 'currency', currency: product.currency }).format(product.price_minor / 100)} CAD</p>
          <dl>{Object.entries(product.attributes).map(([name, value]) =>
            <div key={name}><dt>{name}</dt><dd>{String(value)}</dd></div>)}</dl>
        </article>)}</div>
      </section>
      {info && <section id="visit" className="visit"><h2>Hours &amp; contact</h2>
        <p>{info.hours}</p><a href={`mailto:${info.contact}`}>{info.contact}</a></section>}
    </main>
  </>
}

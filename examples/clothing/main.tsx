import { Storefront } from '../shared/Storefront'
import { createRoot } from 'react-dom/client'

createRoot(document.getElementById('root')!).render(
  <Storefront business="cedar-cloth" heading="Cedar & Cloth" description="Explore our collection of linen and canvas staples." section="The collection" />
)

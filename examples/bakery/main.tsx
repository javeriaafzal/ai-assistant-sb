import { Storefront } from '../shared/Storefront'
import { createRoot } from 'react-dom/client'

createRoot(document.getElementById('root')!).render(
  <Storefront business="little-bakery" heading="Cakes for the whole table." description="Explore celebration cakes and everyday pastries from The Little Bakery." section="The bakery menu" />
)

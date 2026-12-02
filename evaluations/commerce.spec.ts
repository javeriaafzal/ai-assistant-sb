import { expect, test } from '@playwright/test'

test.skip(process.env.TEST_COMMERCE !== '1', 'Requires an opt-in Phase 2 stack with seeded stock and pickup capacity')

for (const shop of [
  { port: 5173, product: 'chocolate-layer', label: 'Inscription', value: 'Demo', price: '$75.00 CAD' },
  { port: 5174, product: 'linen-shirt', label: 'Size (required)', value: 'Medium', price: '$59.00 CAD' },
]) {
  test(`simulated checkout through the same widget on port ${shop.port}`, async ({ page }) => {
    await page.goto(`http://localhost:${shop.port}/`)
    const frame = page.frameLocator('iframe[title="Customer support assistant"]')
    await frame.getByRole('button', { name: 'Chat with us' }).click()
    await frame.getByRole('button', { name: 'Shopping' }).click()
    await frame.getByRole('combobox', { name: 'Product', exact: true }).selectOption(shop.product)
    const option = frame.getByLabel(shop.label, { exact: true })
    if (shop.port === 5173) await option.fill(shop.value)
    else await option.selectOption(shop.value)
    await frame.getByRole('button', { name: 'Add to cart' }).click()
    const pickup = frame.getByRole('combobox', { name: 'Pickup', exact: true })
    await expect(pickup).toBeEnabled()
    await pickup.selectOption({ index: 1 })
    await frame.getByRole('button', { name: 'Review checkout' }).click()
    const review = frame.getByRole('region', { name: 'Checkout review' })
    await expect(review.getByRole('heading', { name: 'Review demo order' })).toBeVisible()
    await expect(review.getByText(shop.price, { exact: true }).first()).toBeVisible()
    await expect(frame.getByText('No demo orders yet.')).toBeVisible()
    await review.getByRole('button', { name: 'Confirm demo order' }).click()
    const receipt = frame.getByRole('region', { name: 'Demo receipt' })
    await expect(receipt.getByText(/^DEMO-/)).toBeVisible()
    await expect(frame.getByText('Your cart is empty.')).toBeVisible()
  })
}

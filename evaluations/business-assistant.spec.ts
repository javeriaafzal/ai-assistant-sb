import { expect, test } from '@playwright/test'

const email = process.env.TEST_OWNER_EMAIL
const password = process.env.TEST_OWNER_PASSWORD

test.skip(process.env.TEST_OWNER_DEMO !== '1' || !email || !password, 'Requires local demo owner memberships')

test('simulated order appears only in its business assistant', async ({ page, request }) => {
  const shopper = await page.context().newPage()
  await shopper.goto('http://localhost:5173/')
  const widget = shopper.frameLocator('iframe[title="Customer support assistant"]')
  await widget.getByRole('button', { name: 'Chat with us' }).click()
  await widget.getByRole('button', { name: 'Shopping' }).click()
  await widget.getByRole('combobox', { name: 'Product', exact: true }).selectOption('lemon-celebration')
  await widget.getByRole('button', { name: 'Add to cart', exact: true }).click()
  await widget.getByRole('combobox', { name: 'Pickup', exact: true }).selectOption({ index: 1 })
  await widget.getByRole('button', { name: 'Review checkout' }).click()
  await widget.getByRole('button', { name: 'Confirm demo order' }).click()
  const reference = widget.getByRole('region', { name: 'Demo receipt' }).getByText(/^DEMO-/)
  await expect(reference).toBeVisible()
  const order = await reference.innerText()

  await page.route('**/v1/owner/businesses', async route => {
    const response = await route.fetch()
    if (!response.ok()) return route.fulfill({ response })
    const businesses = await response.json()
    await route.fulfill({ response, json: [
      { public_id: 'duplicate-bakery-test', name: 'The Little Bakery', published: false },
      ...businesses,
    ] })
  })
  await page.goto('http://localhost:5176/')
  await page.getByLabel('Email', { exact: true }).fill(email!)
  await page.getByLabel('Password', { exact: true }).fill(password!)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByTestId('business-duplicate-bakery-test')).toContainText('duplicate-bakery-test')
  await page.getByTestId('business-little-bakery').click()
  const assistant = page.getByRole('region', { name: 'Business Assistant', exact: true })
  await assistant.getByLabel('Business question').fill('Show recorded orders today')
  await assistant.getByRole('button', { name: 'Ask about this business' }).click()
  await expect(assistant.getByText(order, { exact: true })).toBeVisible()
  await page.getByTestId('business-cedar-cloth').click()
  await expect(assistant).toHaveCount(1)
  await expect(assistant.getByText(/^Cedar & Cloth/)).toBeVisible()
  await assistant.getByLabel('Business question').fill('Show recorded orders today')
  await assistant.getByRole('button', { name: 'Ask about this business' }).click()
  await expect(assistant.getByRole('heading', { name: 'Recorded orders' }).last()).toBeVisible()
  await expect(assistant.getByText(order, { exact: true })).toHaveCount(0)

  const session = await request.post('http://localhost:8000/v1/sessions', {
    data: { public_id: 'little-bakery', embed_origin: 'http://localhost:5173' },
  })
  const credential = (await session.json()).token
  const denied = await request.get('http://localhost:8000/v1/owner/businesses/little-bakery/assistant/conversations', {
    headers: { Authorization: 'Bearer ' + credential },
  })
  expect(denied.status()).toBe(401)
})

test('owner approves a stock change and receives a local briefing', async ({ page, request }) => {
  test.skip(process.env.TEST_OWNER_AUTOMATION !== '1', 'Requires the local automation worker')
  test.setTimeout(100000)
  const session = await request.post('http://localhost:8000/v1/sessions', {
    data: { public_id: 'little-bakery', embed_origin: 'http://localhost:5173' },
  })
  expect(session.ok()).toBeTruthy()
  const credential = (await session.json()).token
  const headers = { Authorization: 'Bearer ' + credential, 'X-Business': 'little-bakery' }
  const stockQuantity = async () => {
    const response = await request.get('http://localhost:8000/v1/inventory/vanilla-mini', { headers })
    expect(response.ok(), 'Seeded bakery must have vanilla-mini inventory').toBeTruthy()
    const quantity = (await response.json()).available_quantity
    expect(Number.isInteger(quantity), 'Available inventory must be known').toBeTruthy()
    return quantity as number
  }
  const originalStock = await stockQuantity()
  await page.goto('http://localhost:5176/')
  await page.getByLabel('Email', { exact: true }).fill(email!)
  await page.getByLabel('Password', { exact: true }).fill(password!)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByTestId('business-little-bakery').click()
  const assistant = page.getByRole('region', { name: 'Business Assistant', exact: true })
  const notices = page.getByRole('region', { name: 'Owner notifications', exact: true })
  const workspace = page.getByRole('navigation', { name: 'Workspace' })
  await workspace.getByRole('button', { name: 'Notifications' }).click()
  await notices.getByLabel('Low-stock alerts').check()
  await notices.getByLabel('Capture a local email copy').check()
  await notices.getByRole('button', { name: 'Save notification settings' }).click()
  await expect(notices.getByText('Notification settings saved.')).toBeVisible()

  const ask = async (text: string) => {
    await assistant.getByLabel('Business question').fill(text)
    await assistant.getByRole('button', { name: 'Ask about this business' }).click()
    await expect(assistant.getByLabel('Business question')).toHaveValue('')
  }
  await workspace.getByRole('button', { name: 'Business assistant' }).click()
  await ask('Show inventory')
  const inventory = assistant.getByRole('region', { name: 'Inventory', exact: true }).last()
  const note = inventory.getByText(/Low stock means fewer than [0-9]+ available units/)
  const threshold = Number((await note.innerText()).match(/fewer than ([0-9]+)/)?.[1])
  expect(threshold).toBeGreaterThan(0)

  const setStock = async (before: number, after: number) => {
    if (before === after) return
    const links = assistant.getByRole('link', { name: 'Review proposal' })
    const existing = await links.count()
    await ask('Set stock for vanilla-mini to ' + after)
    await expect(links).toHaveCount(existing + 1)
    const link = links.last()
    const target = await link.getAttribute('href')
    expect(target).toMatch(/^#proposal-/)
    const proposal = assistant.locator(target!)
    await expect(proposal.getByText('Before ' + before + ' → after ' + after, { exact: true })).toBeVisible()
    await proposal.getByRole('button', { name: 'Approve exact change' }).click()
    await expect(proposal.getByText(/^approved/)).toBeVisible()
  }

  try {
    const startingStock = Math.max(originalStock, threshold)
    await setStock(originalStock, startingStock)
    await setStock(startingStock, 0)
    await workspace.getByRole('button', { name: 'Notifications' }).click()
    await notices.getByRole('button', { name: 'Queue test briefing' }).click()
    await expect(notices.getByText(/^Test briefing queued/)).toBeVisible()
    await expect.poll(async () => {
      await notices.getByRole('button', { name: 'Refresh inbox' }).click()
      return await notices.getByText(/vanilla-mini: 0 available/).count()
    }, { timeout: 30000 }).toBeGreaterThan(0)
    await expect(notices.getByRole('heading', { name: 'Low stock', exact: true, level: 3 }).first()).toBeVisible()
    await expect.poll(async () => {
      await notices.getByRole('button', { name: 'Refresh inbox' }).click()
      return await notices.locator('article').filter({ has: page.getByRole('heading', { name: 'Test briefing', exact: true }) }).filter({ has: page.getByRole('button', { name: 'Acknowledge' }) }).count()
    }, { timeout: 20000 }).toBeGreaterThan(0)
    const briefing = notices.locator('article').filter({ has: page.getByRole('heading', { name: 'Test briefing', exact: true }) }).filter({ has: page.getByRole('button', { name: 'Acknowledge' }) }).first()
    await briefing.getByRole('button', { name: 'Acknowledge' }).click()
    await expect(notices.locator('article').filter({ has: page.getByRole('heading', { name: 'Test briefing', exact: true }) }).first().getByText(/^Acknowledged/)).toBeVisible()
  } finally {
    const current = await stockQuantity()
    if (current !== originalStock) {
      await workspace.getByRole('button', { name: 'Business assistant' }).click()
      await setStock(current, originalStock)
    }
  }
})

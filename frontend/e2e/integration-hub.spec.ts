import { expect, test, type Page } from '@playwright/test'

const officeDescription = 'Compare and generate Office and PDF documents.'
const officeDetails =
  'Compare workbook revisions to identify changed rows and cells before handing off an updated file.'

const integrations = [
  {
    id: 'jira',
    name: 'JIRA',
    configured: true,
    status: 'ready',
    description: 'Issues, subtasks and change control.',
    capabilities: ['issues'],
    route: '/jira'
  },
  {
    id: 'doors',
    name: 'IBM Rational DOORS',
    configured: true,
    status: 'attention',
    description: 'Requirements modules and controlled DXL automation.',
    capabilities: ['requirements'],
    route: '/doors/agent'
  },
  {
    id: 'office',
    name: 'Office Document Toolkit',
    configured: true,
    status: 'ready',
    description: officeDescription,
    details: officeDetails,
    capabilities: ['document-comparison'],
    route: '/compare/excel'
  },
  {
    id: 'docproof',
    name: 'DocProof',
    configured: true,
    status: 'ready',
    description: 'Published document issue lookup for compliance workflows.',
    capabilities: ['published-issue'],
    route: null
  },
  {
    id: 'teamcenter',
    name: 'Teamcenter',
    configured: false,
    status: 'attention',
    description: 'Controlled updates to PLM objects.',
    capabilities: ['saved-queries'],
    route: '/teamcenter/agent'
  },
  {
    id: 'media',
    name: 'Media Toolkit',
    configured: false,
    status: 'attention',
    description: 'Convert videos and estimate output size.',
    capabilities: ['conversion'],
    route: '/media-converter'
  }
]

const officeHealth = {
  status: 'degraded',
  detail: 'Core parsers are ready; presentation preview tools are missing.',
  checked_at: '2026-12-07T08:00:00Z',
  latency_ms: 37,
  source: 'cache'
}

const docproofHealth = {
  status: 'unavailable',
  detail: 'Live checks are temporarily paused after repeated failures.',
  checked_at: '2026-12-07T08:00:00Z',
  latency_ms: 0,
  source: 'circuit'
}

const mediaHealth = {
  status: 'unavailable',
  detail: 'The configured media converter was not found.',
  checked_at: '2026-12-07T08:00:00Z',
  latency_ms: 0,
  source: 'live'
}

const probeResults = new Map([
  ['office', officeHealth],
  ['docproof', docproofHealth],
  ['media', mediaHealth]
])

for (const { theme, width } of [
  { theme: 'light', width: 1440 },
  { theme: 'dark', width: 320 }
]) {
  test(`personal integrations validate credentials and confirm disconnection of open allocations (${theme}, ${width})`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await mockHub(page, theme)
    const connection = { mode: 'personal', can_connect: true, state: 'disconnected', version: 1 }
    await page.route('**/api/integrations/', (route) =>
      route.fulfill({
        json: {
          integrations: [
            { ...integrations.find(({ id }) => id === 'docproof'), connection },
            {
              id: 'numarator',
              name: 'Numarator',
              configured: true,
              status: 'ready',
              description: 'Cover page numbers.',
              route: null,
              connection
            },
            {
              id: 'ai-chat',
              name: 'AI Chat Service',
              configured: false,
              status: 'attention',
              description: 'AI for assistant and assessments.',
              route: null,
              connection: { ...connection, can_connect: false }
            },
            {
              ...integrations.find(({ id }) => id === 'jira'),
              configured: false,
              status: 'attention'
            }
          ]
        }
      })
    )
    await page.route('**/api/integrations/docproof/connection/', async (route) => {
      expect(route.request().postDataJSON()).toEqual({ jsessionid: 'test-docproof-cookie' })
      await route.fulfill({ json: { state: 'connected', version: 2 } })
    })
    await page.route('**/api/integrations/numarator/connection/', async (route) => {
      switch (route.request().method()) {
        case 'POST':
          expect(route.request().postDataJSON()).toEqual({ token: 'test-numbering-token' })
          await route.fulfill({ status: 202, json: { state: 'checking', version: 2 } })
          return
        case 'GET':
          await route.fulfill({ json: { state: 'connected', version: 2 } })
          return
        case 'DELETE': {
          const confirmation = route.request().postDataJSON()
          if (confirmation.confirm_open_allocations) {
            expect(confirmation).toEqual({ confirm_open_allocations: true, connection_version: 2 })
            await route.fulfill({ status: 204 })
          } else {
            expect(confirmation).toEqual({ confirm_open_allocations: false, connection_version: 2 })
            await route.fulfill({
              status: 409,
              json: {
                code: 'NUMARATOR_OPEN_ALLOCATIONS',
                detail: 'Some allocations are still open.',
                open_allocations: 2,
                connection_version: 2
              }
            })
          }
        }
      }
    })

    await page.goto('/app/integrations?connect=docproof')
    const docproof = page.getByRole('dialog', { name: 'Connect to DocProof' })
    const docproofCard = page.locator('.integration-card').filter({ hasText: 'DocProof' })
    await expect(docproofCard).toBeVisible()
    const docproofStatus = docproofCard.getByRole('status')
    await expect(docproofStatus.getByText('Configured', { exact: true })).toBeVisible()
    await expect(docproofStatus.getByText('Connection required', { exact: true })).toBeVisible()
    const docproofHeight = (await docproofCard.boundingBox())!.height
    await docproof.getByLabel('JSESSIONID').fill('test-docproof-cookie')
    await docproof.getByRole('button', { name: 'Connect', exact: true }).click()
    await expect(
      docproofCard.getByRole('button', { name: 'Disconnect from DocProof' })
    ).toBeVisible()
    await expect(docproofCard.getByRole('button', { name: /^Open/ })).toHaveCount(0)
    await expect(docproofStatus.getByText('Configured', { exact: true })).toBeVisible()
    await expect(docproofStatus.getByText('Connected', { exact: true })).toBeVisible()
    expect((await docproofCard.boundingBox())!.height).toBeCloseTo(docproofHeight, 0)

    const numaratorCard = page.locator('.integration-card').filter({ hasText: 'Numarator' })
    const numaratorHeight = (await numaratorCard.boundingBox())!.height
    await numaratorCard.getByRole('button', { name: 'Connect to Numarator' }).click()
    const numarator = page.getByRole('dialog', { name: 'Connect to Numarator' })
    await numarator.getByLabel('API token').fill('test-numbering-token')
    await numarator.getByRole('button', { name: 'Connect', exact: true }).click()
    const disconnect = numaratorCard.getByRole('button', { name: 'Disconnect from Numarator' })
    await disconnect.click()
    const confirmation = page.getByRole('dialog', { name: 'Disconnect from Numarator?' })
    await expect(confirmation).toContainText('2 open allocations')
    await confirmation.getByRole('button', { name: 'Cancel' }).click()
    await expect(disconnect).toBeVisible()
    await disconnect.click()
    await confirmation.getByRole('button', { name: 'Disconnect', exact: true }).click()
    await expect(numaratorCard.getByRole('button', { name: 'Connect to Numarator' })).toBeVisible()
    expect((await numaratorCard.boundingBox())!.height).toBeCloseTo(numaratorHeight, 0)

    for (const name of ['AI Chat Service', 'JIRA']) {
      const card = page.locator('.integration-card').filter({ hasText: name })
      const status = card.getByRole('status')
      await expect(status.getByText('Connection required', { exact: true })).toBeVisible()
      await expect(status.getByText('Needs configuration', { exact: true })).toBeVisible()
      await expect(card.getByText('Needs configuration', { exact: true })).toHaveCount(1)
      await expect(
        status.locator('.n-tag').filter({ hasText: 'Needs configuration' }).locator('svg')
      ).toBeVisible()
      await expect(card.getByRole('button', { name: /^Connect|^Open|^Disconnect/ })).toHaveCount(0)
    }
    await expect(page).not.toHaveURL(/test-docproof-cookie|test-numbering-token/)
    expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(
      /test-docproof-cookie|test-numbering-token/
    )
  })
}

async function mockHub(page: Page, theme: string) {
  await page.route('**/api/**', (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    let json: unknown = { count: 0, results: [] }
    switch (url.pathname) {
      case '/api/session/':
        json = {
          state: 'authenticated',
          user: {
            id: 7,
            username: 'operator',
            is_superuser: false,
            permissions: [],
            preferences: { theme, has_particles: false }
          }
        }
        break
      case '/api/users/preferences/':
        json = { theme, has_particles: false }
        break
      case '/api/projects/':
        json = []
        break
      case '/api/integrations/jira/session/':
        json = { state: 'disconnected', user: null, expires_at: null }
        break
      case '/api/integrations/':
        json = {
          integrations: integrations.map((item) => ({
            ...item,
            health: url.searchParams.has('probe') ? probeResults.get(item.id) : undefined
          }))
        }
        break
    }
    return route.fulfill({ json })
  })
}

test('Teamcenter opens and verifies its configured account from the Hub', async ({ page }) => {
  await mockHub(page, 'light')
  const teamcenter = integrations.find(({ id }) => id === 'teamcenter')!
  await page.route('**/api/integrations/', (route) =>
    route.fulfill({
      json: { integrations: [{ ...teamcenter, configured: true, status: 'ready' }] }
    })
  )
  let verified = false
  await page.route('**/api/integrations/teamcenter/probe/', (route) => {
    expect(route.request().method()).toBe('POST')
    verified = true
    return route.fulfill({ json: { connected: true } })
  })
  await page.goto('/app/integrations')
  await page.getByRole('button', { name: 'Verify connection' }).click()
  await expect(page.getByText('Teamcenter connection verified.')).toBeVisible()
  expect(verified).toBe(true)
  await expect(page.getByRole('button', { name: /^Connect to Teamcenter/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Open Teamcenter' }).click()
  await expect(page).toHaveURL(/\/app\/teamcenter\/agent$/)
})

for (const theme of ['light', 'dark']) {
  for (const width of [320, 1440]) {
    test(`integration cards keep actions and live check details in place (${theme}, ${width})`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await mockHub(page, theme)
      await page.goto('/app/integrations')

      const cards = page.locator('.integration-card')
      const doors = cards.filter({ hasText: 'IBM Rational DOORS' })
      const office = cards.filter({ hasText: 'Office Document Toolkit' })
      const jira = cards.filter({ hasText: 'JIRA' }).first()
      const docproof = cards.filter({ hasText: 'DocProof' })
      const teamcenter = cards.filter({ hasText: 'Teamcenter' })
      const media = cards.filter({ hasText: 'Media Toolkit' })
      await expect(page.getByText('4 / 6 configured', { exact: true })).toBeVisible()
      await expect(doors.getByText('Configured', { exact: true })).toBeVisible()
      await expect(doors.getByText('Worker offline', { exact: true })).toBeVisible()
      const teamcenterStatus = teamcenter.getByRole('status')
      await expect(teamcenterStatus.getByText('Needs configuration', { exact: true })).toBeVisible()
      await expect(teamcenterStatus.getByText('Connection required', { exact: true })).toHaveCount(
        0
      )
      await expect(doors.getByRole('button', { name: 'Open DOORS' })).toBeDisabled()
      await expect(office.getByText(officeDescription, { exact: true })).toBeVisible()
      const officeAction = office.getByRole('button', { name: 'Open Office Toolkit' })
      await expect(officeAction).toBeEnabled()
      await expect(docproof.getByRole('button', { name: 'Details for DocProof' })).toBeVisible()
      await expect(docproof.getByRole('button', { name: /^Open/ })).toHaveCount(0)
      const connectJira = jira.getByRole('button', { name: 'Connect to JIRA', exact: true })
      await expect(connectJira).toBeVisible()
      const jiraStatus = jira.getByRole('status')
      await expect(jiraStatus.getByText('Configured', { exact: true })).toBeVisible()
      await expect(jiraStatus.getByText('Connection required', { exact: true })).toBeVisible()
      if (width === 1440) {
        const jiraAction = (await connectJira.boundingBox())!
        const officeButton = (await officeAction.boundingBox())!
        expect(jiraAction.y + jiraAction.height).toBeCloseTo(
          officeButton.y + officeButton.height,
          0
        )
      }
      const originalHeight = (await office.boundingBox())!.height
      const originalDocproofHeight = (await docproof.boundingBox())!.height
      const originalMediaHeight = (await media.boundingBox())!.height

      await page.getByRole('button', { name: 'Run live checks' }).click()
      await expect(office.getByText('Degraded', { exact: true })).toBeVisible()
      expect((await office.boundingBox())!.height).toBeCloseTo(originalHeight, 0)
      expect((await docproof.boundingBox())!.height).toBeCloseTo(originalDocproofHeight, 0)
      await expect(media.getByText('Unavailable', { exact: true })).toBeVisible()
      expect((await media.boundingBox())!.height).toBeCloseTo(originalMediaHeight, 0)
      await expect(page.getByText(officeHealth.detail)).toHaveCount(0)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true
      )
      await page.screenshot({
        path: `test-results/integration-hub-cards-${theme}-${width}.png`,
        animations: 'disabled'
      })

      const details = office.getByRole('button', { name: 'Details for Office Document Toolkit' })
      await details.focus()
      await details.press('Enter')
      const dialog = page.getByRole('dialog', { name: 'Office Document Toolkit details' })
      await expect(dialog.getByText(officeHealth.detail)).toBeVisible()
      await expect(dialog.getByText(officeDescription, { exact: true })).toHaveCount(0)
      await expect(dialog.getByText(officeDetails, { exact: true })).toBeVisible()
      await expect(dialog.getByText('07.12.2026 11:00')).toBeVisible()
      await expect(dialog.getByText('37 ms', { exact: true })).toBeVisible()
      await expect(dialog.getByText('Cached result', { exact: true })).toBeVisible()
      await dialog.screenshot({
        path: `test-results/integration-hub-details-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await page.keyboard.press('Escape')
      await expect(dialog).toBeHidden()
      await expect(details).toBeFocused()

      await docproof.getByRole('button', { name: 'Details for DocProof' }).click()
      const paused = page.getByRole('dialog', { name: 'DocProof details' })
      await expect(paused.getByText('Checks paused', { exact: true })).toBeVisible()
      await expect(paused.getByText('Checked at', { exact: true })).toHaveCount(0)
      await expect(paused.getByText('0 ms', { exact: true })).toHaveCount(0)
      await page.keyboard.press('Escape')
      await expect(paused).toBeHidden()
      await officeAction.click()
      await expect(page).toHaveURL(/\/app\/compare$/)
    })
  }
}

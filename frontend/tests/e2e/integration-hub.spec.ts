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
    route: '/doors/poclinker'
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
    route: '/teamcenter'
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
  stage: 'Preview tools',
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
  stage: 'FFmpeg',
  detail: 'The configured media converter was not found.',
  checked_at: '2026-12-07T08:00:00Z',
  latency_ms: 0,
  source: 'live'
}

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
    const docproofConnection = { ...connection, name: '' }
    await page.route('**/api/integrations/', (route) =>
      route.fulfill({
        json: {
          integrations: [
            { ...integrations.find(({ id }) => id === 'docproof'), connection: docproofConnection },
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
      if (route.request().method() === 'DELETE') {
        Object.assign(docproofConnection, { state: 'disconnected', version: 3, name: '' })
        await route.fulfill({ status: 204 })
        return
      }
      expect(route.request().postDataJSON()).toEqual({ jsessionid: 'test-docproof-cookie' })
      const connected = { state: 'connected', version: 2, name: 'Deneme Üyesi' }
      Object.assign(docproofConnection, connected)
      await route.fulfill({ json: connected })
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
    await expect(docproofCard).toHaveAttribute('data-status', 'pending')
    const docproofStatus = docproofCard.getByRole('status')
    await expect(docproofStatus.getByText('Configured', { exact: true })).toBeVisible()
    await expect(docproofStatus.getByText('Connection required', { exact: true })).toBeVisible()
    await expect(docproofCard.getByRole('img', { name: /Sign-in.*DocProof/ })).toBeVisible()
    await docproof.getByLabel('JSESSIONID').fill('test-docproof-cookie')
    await docproof.getByRole('button', { name: 'Connect', exact: true }).click()
    await expect(
      docproofCard.getByRole('button', { name: 'Disconnect from DocProof' })
    ).toBeVisible()
    await expect(docproofCard.getByRole('button', { name: /^Open/ })).toHaveCount(0)
    await expect(docproofStatus.getByText('Configured', { exact: true })).toBeVisible()
    await expect(docproofStatus.getByText('Connected', { exact: true })).toBeVisible()
    const memberName = docproofStatus.getByText('Deneme Üyesi', { exact: true })
    await expect(memberName).toBeVisible()
    await page.reload()
    await expect(memberName).toBeVisible()
    await expect(docproofCard).toHaveAttribute('data-status', 'ready')
    await expect(docproofCard.getByRole('img', { name: /Sign-in.*DocProof/ })).toHaveCount(0)
    await docproofCard.getByRole('button', { name: 'Disconnect from DocProof' }).click()
    await expect(docproofStatus.getByText('Connection required', { exact: true })).toBeVisible()
    await expect(memberName).toHaveCount(0)

    const numaratorCard = page.locator('.integration-card').filter({ hasText: 'Numarator' })
    await numaratorCard.getByRole('button', { name: 'Connect to Numarator' }).click()
    const numarator = page.getByRole('dialog', { name: 'Connect to Numarator' })
    await numarator.getByLabel('API token').fill('test-numbering-token')
    await numarator.getByRole('button', { name: 'Connect', exact: true }).click()
    const disconnect = numaratorCard.getByRole('button', { name: 'Disconnect from Numarator' })
    await expect(numaratorCard).toHaveAttribute('data-status', 'ready')
    await disconnect.click()
    const confirmation = page.getByRole('dialog', { name: 'Disconnect from Numarator?' })
    await expect(confirmation).toContainText('2 open allocations')
    await confirmation.getByRole('button', { name: 'Cancel' }).click()
    await expect(disconnect).toBeVisible()
    await disconnect.click()
    await confirmation.getByRole('button', { name: 'Disconnect', exact: true }).click()
    await expect(numaratorCard.getByRole('button', { name: 'Connect to Numarator' })).toBeVisible()
    await expect(numaratorCard).toHaveAttribute('data-status', 'pending')
    await expect(numaratorCard.getByRole('img', { name: /Sign-in.*Numarator/ })).toBeVisible()

    for (const name of ['AI Chat Service', 'JIRA']) {
      const card = page.locator('.integration-card').filter({ hasText: name })
      await expect(card).toHaveAttribute('data-status', 'setup')
      const status = card.getByRole('status')
      await expect(status.getByText('Connection required', { exact: true })).toBeVisible()
      await expect(status.getByText('Needs configuration', { exact: true })).toBeVisible()
      const setupHint = status.getByText('Ask an administrator to finish setup.')
      await expect(setupHint).toBeVisible()
      const hint = (await setupHint.boundingBox())!
      const tag = (await status.getByText('Needs configuration', { exact: true }).boundingBox())!
      const path = (await status.getByRole('img', { name: /Setup/ }).boundingBox())!
      expect(hint.y).toBeGreaterThanOrEqual(tag.y + tag.height + 8)
      expect(path.y).toBeGreaterThanOrEqual(hint.y + hint.height + 6)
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
  const probeResults = new Map([
    ['office', officeHealth],
    ['docproof', docproofHealth],
    ['media', mediaHealth]
  ])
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
  return probeResults
}

test('Revision Lookup compares an Excel selection in order and isolates service failures', async ({
  page
}, testInfo) => {
  await mockHub(page, 'dark')
  await page.setViewportSize({ width: 1366, height: 768 })
  const published: string[] = []
  await page.route('**/api/integrations/*/connection/', (route) =>
    route.fulfill({ json: { state: 'connected', configured: true, can_connect: true } })
  )
  await page.route('**/api/integrations/teamcenter/document-issue/', (route) => {
    const query = route.request().postDataJSON().document_number
    const number = query === 'Flight manual' ? 'DOC-2' : query
    const name = number === 'DOC-2' ? 'Flight manual' : 'Test report'
    const hit = {
      name,
      document_number: number,
      issue: '3',
      statuses: ['Released'],
      released_at: '2026-01-01T01:05:00+06:00'
    }
    return route.fulfill({
      json: {
        results: [hit, { ...hit, issue: '4', statuses: ['In Work'], released_at: null }],
        next_start: null
      }
    })
  })
  await page.route('**/api/integrations/docproof/search/**', (route) => {
    const number = new URL(route.request().url()).searchParams.get('document_no')!
    published.push(number)
    if (number === 'DOC-3')
      return route.fulfill({
        status: 400,
        json: { detail: 'Unpublished', code: 'DOCPROOF_UNPUBLISHED' }
      })
    return route.fulfill({ json: number === 'DOC-1' ? 3 : 2 })
  })
  await page.goto('/app/teamcenter')
  const input = page.getByLabel('Document names or numbers')
  await input.focus()
  await page.keyboard.insertText(' DOC-1\tFlight manual\r\nDOC-3\r\nDOC-1\r\n')
  await expect(page.getByText('3 unique documents')).toBeVisible()
  await page.getByRole('button', { name: 'Check revisions' }).click()
  await expect(page.getByText('3 of 3 checked')).toBeVisible()
  expect(published.sort()).toEqual(['DOC-1', 'DOC-2', 'DOC-3'])
  const rows = page.locator('.results tbody tr')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0).getByRole('cell')).toHaveText([
    'DOC-1Test report',
    '3',
    '3',
    '31.12.2025 22:05',
    '4',
    'Match'
  ])
  await expect(rows.nth(1).getByRole('cell')).toHaveText([
    'DOC-2Flight manual',
    '2',
    '3',
    '31.12.2025 22:05',
    '4',
    'Different'
  ])
  await expect(rows.nth(2).getByRole('cell')).toHaveText([
    'DOC-3Test report',
    'Not published',
    '3',
    '31.12.2025 22:05',
    '4',
    'Unavailable'
  ])
  await page.screenshot({ path: testInfo.outputPath('batch.png'), animations: 'disabled' })
  await rows.first().getByRole('button', { name: 'DOC-1' }).click()
  const details = page.getByRole('dialog')
  await expect(details.getByText('31.12.2025 22:05')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(details).toBeHidden()
  await input.fill('DOC-4')
  await expect(rows).toHaveCount(0)
  await expect(page.getByText('Administration', { exact: true })).toHaveCount(0)
  await page.goto('/app/management-reports')
  await expect(page).toHaveURL(/\/unauthorized\?/)
})

test('Revision Lookup checks a pasted number once and resolves ambiguous titles in place', async ({
  page
}) => {
  await mockHub(page, 'light')
  const searches: string[] = []
  await page.route('**/api/integrations/*/connection/', (route) =>
    route.fulfill({ json: { state: 'connected', configured: true, can_connect: true } })
  )
  await page.route('**/api/integrations/teamcenter/document-issue/', (route) => {
    const query = route.request().postDataJSON().document_number
    searches.push(query)
    const numbers = query === 'Flight manual' ? ['DOC-1', 'DOC-2'] : [query]
    return route.fulfill({
      json: {
        results: numbers.map((document_number) => ({
          name: 'Flight manual',
          document_number,
          issue: '3',
          statuses: ['Released']
        })),
        next_start: null
      }
    })
  })
  await page.route('**/api/integrations/docproof/search/**', (route) => route.fulfill({ json: 3 }))
  await page.goto('/app/teamcenter')
  const input = page.getByLabel('Document names or numbers')
  await input.fill('DOC-8')
  await expect(page.getByText('1 unique document', { exact: true })).toBeVisible()
  expect(searches).toEqual([])
  await input.press('Enter')
  await expect(page.getByText('1 of 1 checked')).toBeVisible()
  await input.fill('')
  await input.evaluate((node) => {
    const data = new DataTransfer()
    data.setData('text/plain', 'DOC-9\r\n')
    node.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })
    )
  })
  await expect(input).toHaveValue('DOC-9')
  await expect(page.getByText('1 of 1 checked')).toBeVisible()
  expect(searches).toEqual(['DOC-8', 'DOC-9'])
  await input.fill('DOC-3\nFlight manual')
  await input.press('Control+Enter')
  await page.getByRole('button', { name: 'DOC-2', exact: true }).click()
  await expect(input).toHaveValue('DOC-3\nDOC-2')
  await expect(page.getByText('2 of 2 checked')).toBeVisible()
  expect(searches.slice(2, 4).sort()).toEqual(['DOC-3', 'Flight manual'])
  expect(searches.slice(4)).toEqual(['DOC-2'])
})

test('Revision Lookup explains missing DocProof access without offering a dead end', async ({
  page
}) => {
  await mockHub(page, 'light')
  let dpCalls = 0
  await page.route('**/api/integrations/docproof/connection/', (route) =>
    route.fulfill({ json: { configured: true, can_connect: false, state: 'disconnected' } })
  )
  await page.route('**/api/integrations/docproof/search/**', (route) => {
    dpCalls++
    return route.abort()
  })
  await page.route('**/api/integrations/teamcenter/document-issue/', (route) =>
    route.fulfill({
      json: {
        results: [{ document_number: 'DOC-1', issue: 'A', statuses: ['Released'], name: 'Manual' }],
        next_start: null
      }
    })
  )
  await page.goto('/app/teamcenter')
  await expect(
    page.getByText('DocProof requires Compliance editor access on a project.')
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Connect DocProof' })).toHaveCount(0)
  await page.getByLabel('Document names or numbers').fill('DOC-1')
  await page.getByRole('button', { name: 'Check revisions' }).click()
  await expect(page.locator('.results tbody td')).toHaveText([
    'DOC-1Manual',
    'Access required',
    'A',
    '—',
    '—',
    'Unavailable'
  ])
  expect(dpCalls).toBe(0)
})

test('Revision Lookup allows DocProof alone and can cancel a running batch', async ({ page }) => {
  await mockHub(page, 'light')
  let tcCalls = 0
  await page.route('**/api/integrations/teamcenter/connection/', (route) =>
    route.fulfill({ json: { state: 'disconnected', configured: true } })
  )
  await page.route('**/api/integrations/teamcenter/document-issue/', (route) => {
    tcCalls++
    return route.abort()
  })
  await page.route('**/api/integrations/docproof/search/**', (route) => route.fulfill({ json: 5 }))
  await page.goto('/app/teamcenter')
  await expect(page.getByRole('button', { name: 'Connect Teamcenter' })).toBeVisible()
  const input = page.getByLabel('Document names or numbers')
  await input.fill('DOC-1')
  await input.press('Control+Enter')
  await expect(page.locator('.results tbody td')).toHaveText([
    'DOC-1',
    '5',
    'Connection required',
    '—',
    '—',
    'Unavailable'
  ])
  expect(tcCalls).toBe(0)
  const hold = new Promise<void>((resolve) => page.once('close', () => resolve()))
  await page.route('**/api/integrations/docproof/search/**', () => hold)
  await input.fill('DOC-2\nDOC-3\nDOC-4')
  await input.press('Control+Enter')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(input).toBeEditable()
  await expect(page.getByText('Cancelled · 0 of 3 checked')).toBeVisible()
})

test('JIRA keeps Disconnect available when a live check fails', async ({ page }) => {
  const probeResults = await mockHub(page, 'light')
  probeResults.set('jira', docproofHealth)
  await page.route('**/api/integrations/jira/session/', (route) =>
    route.request().method() === 'DELETE'
      ? route.fulfill({ status: 204 })
      : route.fulfill({ json: { state: 'connected', user: null, expires_at: null } })
  )
  await page.goto('/app/integrations')
  const jira = page.locator('.integration-card').filter({ hasText: 'JIRA' })
  const open = jira.getByRole('button', { name: 'Open JIRA' })
  await expect(jira).toHaveAttribute('data-status', 'ready')
  await expect(open).toBeEnabled()
  await page.getByRole('button', { name: 'Run live checks' }).click()
  await expect(jira).toHaveAttribute('data-status', 'error')
  await expect(open).toHaveCount(0)
  await jira.getByRole('button', { name: 'Disconnect from JIRA' }).click()
  await expect(jira.getByRole('button', { name: 'Connect to JIRA' })).toBeVisible()
  await expect(jira).toHaveAttribute('data-status', 'error')
})

test('Teamcenter opens and verifies a personal session from the Hub', async ({ page }) => {
  await mockHub(page, 'light')
  const teamcenter = integrations.find(({ id }) => id === 'teamcenter')!
  await page.route('**/api/integrations/', (route) =>
    route.fulfill({
      json: {
        integrations: [
          {
            ...teamcenter,
            configured: true,
            status: 'ready',
            connection: { mode: 'personal', state: 'connected', can_connect: true, version: 1 }
          }
        ]
      }
    })
  )
  let verified = false
  await page.route('**/api/integrations/teamcenter/probe/', (route) => {
    expect(route.request().method()).toBe('POST')
    if (!verified) {
      verified = true
      return route.fulfill({ json: { connected: false } })
    }
    return route.fulfill({ json: { connected: true } })
  })
  await page.goto('/app/integrations')
  await page.getByRole('button', { name: 'Verify connection' }).click()
  const fault = page.getByRole('img', { name: /Verification.*Teamcenter/ })
  await expect(fault).toBeVisible()
  await expect(page.getByRole('button', { name: 'Open Teamcenter' })).toHaveCount(0)
  await expect(page.locator('.integration-card')).toHaveAttribute('data-status', 'error')
  await page.getByRole('button', { name: 'Verify connection' }).click()
  await expect(fault).toHaveCount(0)
  await expect(page.locator('.integration-card')).toHaveAttribute('data-status', 'ready')
  await expect(page.getByText('Teamcenter connection verified.')).toBeVisible()
  expect(verified).toBe(true)
  await expect(page.getByRole('button', { name: /^Connect to Teamcenter/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Open Teamcenter' }).click()
  await expect(page).toHaveURL(/\/app\/teamcenter$/)
})

test('desktop catalog keeps all eight services in three rows and marks the offline worker', async ({
  page
}) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await mockHub(page, 'light')
  const services = [
    ['jira', 'JIRA', 'Issues, subtasks and change control.', '/jira'],
    ['teamcenter', 'Teamcenter', 'PLM queries and object properties.', '/teamcenter'],
    ['doors', 'IBM Rational DOORS', 'Requirements and DXL automation.', '/doors/poclinker'],
    ['docproof', 'DocProof', 'Published document issue lookup.', null],
    ['numarator', 'Numarator', 'Controlled document numbering.', null],
    ['office', 'Office Document Toolkit', 'Excel, Word, PDF and Outlook tools.', '/compare/excel'],
    ['ai-chat', 'AI Chat Service', 'Assistant and application guidance.', null],
    ['media', 'Media Toolkit', 'Audio and video conversion.', '/media-converter']
  ]
  await page.route('**/api/integrations/jira/session/', (route) =>
    route.fulfill({ json: { state: 'connected', user: null } })
  )
  await page.route('**/api/integrations/?*', (route) =>
    route.fulfill({
      json: {
        integrations: services.map(([id, name, description, path]) => ({
          id,
          name,
          description,
          route: path,
          configured: true,
          status: id === 'doors' ? 'attention' : 'ready',
          connection:
            path === null
              ? { mode: 'personal', state: 'connected', can_connect: true, version: 1 }
              : undefined,
          health:
            id === 'ai-chat'
              ? undefined
              : { status: id === 'doors' ? 'unavailable' : 'available', source: 'live' }
        }))
      }
    })
  )
  await page.goto('/app/integrations')
  await page.getByRole('button', { name: 'Run live checks' }).click()
  await expect(page.getByText('6 / 8 available')).toBeVisible()
  const cards = page.locator('.integration-card')
  await expect(cards).toHaveCount(8)
  const serviceTags = cards.filter({ hasText: 'DocProof' }).getByRole('status').locator('.n-tag')
  await expect(serviceTags).toHaveText(['Configured', 'Connected', 'Available'])
  const [configured, connected, available] = await serviceTags.evaluateAll((tags) =>
    tags.map((tag) => tag.getBoundingClientRect().toJSON())
  )
  expect(configured.right).toBeLessThanOrEqual(connected.left)
  expect(connected.right).toBeLessThanOrEqual(available.left)
  await expect(cards.getByRole('button', { name: /^Disconnect from/ })).toHaveCount(4)
  await expect(cards.getByRole('button', { name: /^Open / })).toHaveCount(4)
  const chat = cards.filter({ hasText: 'AI Chat Service' })
  await expect(chat).toHaveAttribute('data-status', 'ready')
  await expect(chat.getByRole('button', { name: /^Open/ })).toHaveCount(0)
  await expect(chat.getByRole('button', { name: 'Disconnect from AI Chat Service' })).toBeEnabled()
  await expect(cards.getByRole('img', { name: /needs attention/ })).toHaveCount(1)
  const tops = await cards.evaluateAll((items) =>
    items.map((item) => item.getBoundingClientRect().top)
  )
  expect(new Set(tops).size).toBe(3)
  await expect(cards.last().getByRole('button', { name: 'Open Media Toolkit' })).toBeInViewport({
    ratio: 1
  })
  await page.screenshot({
    path: 'test-results/integration-hub-desktop.png',
    animations: 'disabled'
  })
})

for (const theme of ['light', 'dark']) {
  for (const width of [320, 1440]) {
    test(`integration cards keep actions and live check details in place (${theme}, ${width})`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      const probeResults = await mockHub(page, theme)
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
      for (const card of [doors, teamcenter, media, jira]) {
        await expect(card.getByRole('button', { name: /^Open/ })).toHaveCount(0)
      }
      await expect(doors).toHaveAttribute('data-status', 'error')
      await expect(teamcenter).toHaveAttribute('data-status', 'setup')
      await expect(jira).toHaveAttribute('data-status', 'pending')
      await expect(office).toHaveAttribute('data-status', 'ready')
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
      await expect(jiraStatus.locator('.n-tag')).toHaveText(['Configured', 'Connection required'])
      const [setup, connection] = await jiraStatus
        .locator('.n-tag')
        .evaluateAll((tags) => tags.map((tag) => tag.getBoundingClientRect().toJSON()))
      expect(setup.bottom <= connection.top || setup.right <= connection.left).toBe(true)
      for (const card of [jira, teamcenter, office, doors]) {
        const description = (await card.locator('.integration-description').boundingBox())!
        const firstTag = (await card.getByRole('status').locator('.n-tag').first().boundingBox())!
        const gap = firstTag.y - description.y - description.height
        expect(gap).toBeGreaterThanOrEqual(10)
        expect(gap).toBeLessThanOrEqual(16)
      }
      const configured = (await jiraStatus.getByText('Configured', { exact: true }).boundingBox())!
      const connect = (await connectJira.boundingBox())!
      expect(connect.y).toBeGreaterThanOrEqual(configured.y + configured.height + 12)
      if (width === 1440) {
        const jiraAction = (await connectJira.boundingBox())!
        const officeButton = (await officeAction.boundingBox())!
        expect(jiraAction.y + jiraAction.height).toBeCloseTo(
          officeButton.y + officeButton.height,
          0
        )
      }
      await expect(doors.getByRole('img', { name: /Worker.*DOORS/ })).toBeVisible()
      await expect(teamcenter.getByRole('img', { name: /Setup.*Teamcenter/ })).toBeVisible()
      await expect(office.getByRole('img', { name: /needs attention/ })).toHaveCount(0)

      await page.getByRole('button', { name: 'Run live checks' }).click()
      await expect(office.getByText('Degraded', { exact: true })).toBeVisible()
      await expect(officeAction).toHaveCount(0)
      await expect(office).toHaveAttribute('data-status', 'error')
      await expect(office.getByRole('img', { name: /Preview tools.*Office/ })).toBeVisible()
      await expect(docproof.getByRole('img', { name: /Live check.*DocProof/ })).toBeVisible()
      await expect(media.getByText('Unavailable', { exact: true })).toBeVisible()
      await expect(media.getByRole('img', { name: /FFmpeg.*Media/ })).toBeVisible()
      await expect(office.getByText(officeHealth.detail)).toBeVisible()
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
      probeResults.set('office', { ...officeHealth, status: 'available', detail: 'Parsers ready.' })
      await page.getByRole('button', { name: 'Run live checks' }).click()
      await expect(office).toHaveAttribute('data-status', 'ready')
      await officeAction.click()
      await expect(page).toHaveURL(/\/app\/compare$/)
    })
  }
}

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`Teamcenter connects with personal cookies and lists document issues (${theme})`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await mockHub(page, theme)
    let connected = false
    const state = () => ({
      mode: 'personal',
      configured: true,
      can_connect: true,
      version: connected ? 1 : 0,
      state: connected ? 'connected' : 'disconnected'
    })
    await page.route('**/api/integrations/', (route) =>
      route.fulfill({
        json: {
          integrations: [
            {
              ...integrations.find((item) => item.id === 'teamcenter'),
              configured: true,
              status: 'ready',
              connection: state()
            }
          ]
        }
      })
    )
    await page.route('**/api/integrations/teamcenter/connection/', (route) => {
      if (route.request().method() === 'POST') {
        expect(route.request().postDataJSON()).toEqual({
          jsessionid: 'session-example',
          xsrf_token: 'xsrf-example',
          _csrf: 'csrf-example'
        })
        connected = true
      }
      return route.fulfill({ json: state() })
    })
    const offsets: number[] = []
    await page.route('**/api/integrations/docproof/connection/', (route) =>
      route.fulfill({ json: state() })
    )
    await page.route('**/api/integrations/docproof/search/**', (route) =>
      route.fulfill({ json: 2 })
    )
    await page.route('**/api/integrations/teamcenter/document-issue/', (route) => {
      const input = route.request().postDataJSON()
      offsets.push(input.start)
      expect(input.document_number).toBe('DOC-1')
      expect(connected).toBe(true)
      return route.fulfill({
        json: {
          results: input.start
            ? []
            : [
                {
                  document_number: 'DOC-1',
                  name: 'Example manual',
                  issue: 'B',
                  statuses: ['Released']
                }
              ],
          next_start: input.start ? null : 5
        }
      })
    })
    await page.goto('/app/teamcenter')
    const first = page.getByRole('dialog', { name: 'Connect to DocProof' })
    await expect(first).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(first).toBeHidden()
    await page.getByRole('button', { name: 'Connect Teamcenter' }).click()
    await page.getByLabel('JSESSIONID', { exact: true }).fill('session-example')
    await page.getByLabel('XSRF-TOKEN', { exact: true }).fill('xsrf-example')
    await page.getByLabel('_csrf (optional)', { exact: true }).fill('csrf-example')
    await page.getByRole('button', { name: 'Connect', exact: true }).click()
    await expect(page.getByRole('dialog', { name: 'Connect to Teamcenter' })).toBeHidden()
    await expect(page).toHaveURL(/\/app\/teamcenter$/)
    await expect(page.getByRole('button', { name: 'Connect DocProof' })).toBeVisible()
    const field = page.getByLabel('Document names or numbers', { exact: true })
    await expect(field).toBeVisible()
    await expect(page.getByRole('button', { name: 'Queue property update' })).toHaveCount(0)
    await field.fill('DOC-1')
    await field.press('Control+Enter')
    await expect(page.getByText('Example manual')).toBeVisible()
    expect(offsets).toEqual([0, 5])
    await page.getByRole('button', { name: 'Connect DocProof' }).click()
    await expect(page.getByText('Different', { exact: true })).toBeVisible()
    await expect(field).toHaveValue('DOC-1')
    expect(offsets).toEqual([0, 5])
    await page.getByRole('button', { name: 'DOC-1', exact: true }).click()
    await expect(page.getByText('Released', { exact: true })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByText('Example manual')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width
    )
  })
}

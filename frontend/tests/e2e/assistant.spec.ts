import { expect, test, type Locator, type Page, type Route } from '@playwright/test'

const browserErrors = new WeakMap<Page, string[]>()
test.beforeEach(async ({ page }) => {
  const errors: string[] = []
  browserErrors.set(page, errors)
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.text().includes('Failed to resolve component')) errors.push(message.text())
  })
})
test.afterEach(async ({ page }) => {
  expect(browserErrors.get(page) || []).toEqual([])
})

const application = {
  id: 'pdf-split',
  title: 'PDF Splitter',
  path: '/pdf/split',
  description: 'Split a PDF into separate files.'
}
const reply = {
  answer: 'Open PDF Splitter and select the PDF you want to split.',
  applications: [application],
  sources: [{ id: application.id, title: application.title, path: application.path }]
}

async function shell(page: Page, theme = 'light', language = 'en') {
  let authenticated = true
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.fallback()
    if (path === '/api/session/') {
      if (route.request().method() === 'DELETE') authenticated = false
      if (route.request().method() === 'POST') authenticated = true
      return route.fulfill({
        headers: { 'set-cookie': 'csrftoken=assistant-fixture-csrf; Path=/; SameSite=Lax' },
        json: {
          state: authenticated ? 'authenticated' : 'anonymous',
          user: authenticated
            ? { id: 7, username: 'u12345', preferences: { theme, has_particles: false } }
            : null
        }
      })
    }
    if (path === '/api/users/preferences/')
      return route.fulfill({ json: { theme, language, has_particles: false } })
    if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    if (path === '/api/projects/') return route.fulfill({ json: [] })
    if (path === '/api/attention/')
      return route.fulfill({
        json: {
          generated_at: '2026-12-25T10:00:00Z',
          items: [],
          summary: { total: 0, critical: 0, warning: 0 }
        }
      })
    if (path === '/api/integrations/') return route.fulfill({ json: { integrations: [] } })
    if (path === '/api/integrations/assistant/catalog/')
      return route.fulfill({ json: { status: 'configured', applications: [application] } })
    if (path === '/api/integrations/assistant/chat/') return route.fulfill({ json: reply })
    return route.fulfill({ json: { count: 0, results: [], next: null, previous: null } })
  })
}

async function expectSingleRow(buttons: Locator) {
  const rows = await buttons.evaluateAll((elements) =>
    elements.map((button) => Math.round(button.getBoundingClientRect().top))
  )
  expect(new Set(rows).size).toBe(1)
}

for (const theme of ['light', 'dark']) {
  for (const width of [390, 1440]) {
    test(`home keeps prompts local until send in ${theme} at ${width}px`, async ({
      page
    }, info) => {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 900 })
      await shell(page, theme, 'tr')
      const posts: unknown[] = []
      const answer = ['**Başlık**', reply.answer, '```', 'x'.repeat(256), '```'].join('\n')
      await page.route('**/api/integrations/assistant/chat/', async (route) => {
        posts.push(route.request().postDataJSON())
        await route.fulfill({ json: { ...reply, answer } })
      })
      await page.goto('/app/home')
      const home = page.getByRole('region', { name: 'AW Center', exact: true })
      const examples = home.getByRole('group', { name: 'Örnek sorular' })
      const suggestions = home.getByRole('group', { name: 'Önerilen uygulamalar' })
      const input = home.getByRole('textbox')
      const send = home.getByRole('button', { name: 'Asistana gönder' })
      const prompts = examples.getByRole('button')
      await expect(prompts).toHaveCount(3)
      if (width === 1440) await expectSingleRow(prompts)
      await expect(home.getByRole('img', { name: 'AW Center' })).toHaveJSProperty(
        'naturalWidth',
        512
      )
      await expect(home.getByText(/Öneriler cihazınızda/)).toBeVisible()
      await expect(send).toBeDisabled()
      await expect(examples).toBeInViewport()
      await page.screenshot({ path: info.outputPath('home.png') })
      const calls: string[] = []
      page.on('request', (request) => {
        if (request.url().includes('/api/')) calls.push(request.url())
      })
      const question = 'PDF’yi nasıl bölerim?'
      await examples.getByRole('button', { name: question }).click()
      await expect(input).toHaveValue(question)
      await expect(input).toBeFocused()
      await expect(suggestions.getByRole('button').first()).toContainText('PDF böl')
      await expect(examples).toHaveCount(0)
      await input.fill('iki excel dosyasını karşılaştırmak istiyorum')
      await expect(suggestions.getByRole('button').first()).toContainText('Dosya karşılaştır')
      await page.screenshot({ path: info.outputPath('suggestions.png') })
      await input.fill('qwxzyzz')
      await expect(home.getByText('Eşleşen uygulama bulunamadı.')).toBeVisible()
      await input.clear()
      await expect(examples).toBeVisible()
      await input.fill(question)
      await input.press('Shift+Enter')
      await expect(input).toHaveValue(question + '\n')
      expect(calls).toEqual([])
      await input.fill(question)
      await input.press('Enter')
      const log = home.getByRole('log')
      await expect(log).toContainText(reply.answer)
      await expect(log.locator('p strong')).toHaveText('Başlık')
      await expect(log.locator('pre code')).toHaveText('x'.repeat(256))
      expect(await log.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true)
      await expect(panel(page)).toHaveCount(0)
      await expect(page).toHaveURL(/\/app\/home$/)
      expect(posts).toEqual([{ message: question, history: [], current_path: '/home' }])
      await expect(input).toHaveValue('')
      await expect(send).toBeInViewport()
      await page.screenshot({ path: info.outputPath('chat.png') })
      await input.fill('Peki ya Excel?')
      await send.click()
      await expect(log.getByRole('article', { name: 'Assistant response' })).toHaveCount(2)
      expect(posts[1]).toEqual({
        message: 'Peki ya Excel?',
        history: [
          { role: 'user', content: question },
          { role: 'assistant', content: answer }
        ],
        current_path: '/home'
      })
      await home.getByRole('button', { name: 'Yeni sohbet' }).click()
      await expect(examples).toBeVisible()
      await expect(log).toHaveCount(0)
      await input.fill('PDF parçala')
      await suggestions.getByRole('button', { name: 'PDF böl' }).click()
      await expect(page).toHaveURL(/\/app\/pdf\/split$/)
      expect(posts).toHaveLength(2)
    })
  }
}

test('home fits three prompts and three matching applications in one desktop row', async ({
  page
}, info) => {
  await page.setViewportSize({ width: 1024, height: 768 })
  await shell(page)
  await page.route('**/api/session/', (route) =>
    route.fulfill({
      json: {
        state: 'authenticated',
        user: {
          id: 7,
          username: 'u12345',
          permissions: [
            { codename: 'use_jira_subtasks', content_type: { app_label: 'integrations' } }
          ]
        }
      }
    })
  )
  await page.goto('/app/home')
  const home = page.getByRole('region', { name: 'AW Center', exact: true })
  const examples = home.getByRole('group', { name: 'Example prompts' }).getByRole('button')
  await expect(examples).toHaveCount(3)
  await expect(examples.last()).toContainText('Jira subtask')
  await expectSingleRow(examples)
  await page.screenshot({ path: info.outputPath('jira.png') })
  await examples.last().click()
  const results = home.getByRole('group', { name: 'Suggested applications' }).getByRole('button')
  await expect(results.first()).toContainText('JIRA')
  await home.getByRole('textbox').fill('PDF')
  await expect(results).toHaveCount(3)
  await expectSingleRow(results)
  await page.screenshot({ path: info.outputPath('applications.png') })
})

test('home keeps app links, recent activity and alerts accessible with chat disconnected', async ({
  page
}) => {
  await shell(page)
  await page.route('**/api/integrations/assistant/catalog/', (route) =>
    route.fulfill({ json: { status: 'disconnected', applications: [application] } })
  )
  await page.goto('/app/home')
  const input = page.getByRole('textbox', { name: 'Find a tool or ask the assistant' })
  await expect(page.getByRole('button', { name: 'Connect AI Chat' })).toBeVisible()
  await input.fill('PDF split')
  await expect(page.getByRole('button', { name: 'Send to assistant' })).toBeDisabled()
  await expect(page.getByRole('group', { name: 'Suggested applications' })).toContainText('Split')
  const recent = page.getByRole('button', { name: 'Recent', exact: true })
  await recent.click()
  const activity = page.getByRole('dialog', { name: 'Recent activity' })
  await expect(activity.getByText('No recent completed work.')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(activity).toBeHidden()
  await expect(recent).toBeFocused()
  await expect(page.getByRole('button', { name: 'Jobs needing attention' })).toBeInViewport()
  await expect(page.locator('#attention')).toHaveCount(0)
  await expect(input).toBeInViewport()
  await expect(input).toHaveValue('PDF split')
  let state = 'disconnected'
  await page.route('**/api/integrations/ai-chat/connection/', (route) => {
    if (route.request().method() === 'POST') state = 'connected'
    return route.fulfill({
      json: { state, version: state === 'connected' ? 2 : 1, configured: true, can_connect: true }
    })
  })
  await page.route('**/api/integrations/assistant/catalog/', (route) =>
    route.fulfill({
      json: { status: state === 'connected' ? 'configured' : state, applications: [application] }
    })
  )
  await page.getByRole('button', { name: 'Connect AI Chat' }).click()
  const dialog = page.getByRole('dialog', { name: 'Connect to AI Chat' })
  await dialog.locator('input').fill('fixture-only')
  await dialog.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(dialog).toBeHidden()
  await expect(page).toHaveURL(/\/app\/home$/)
  await expect(input).toHaveValue('PDF split')
  await expect(page.getByRole('button', { name: 'Send to assistant' })).toBeEnabled()
})

test('the notification beside Recent opens jobs that need attention', async ({ page }) => {
  await shell(page)
  await page.route(
    (url) => url.pathname === '/api/jobs/' && url.searchParams.get('attention') === 'true',
    (route) => route.fulfill({ json: { count: 3, results: [], next: null, previous: null } })
  )
  await page.goto('/app/home')
  const recent = page.getByRole('button', { name: 'Recent', exact: true })
  const notification = page.getByRole('button', { name: 'Jobs needing attention · 3' })
  await expect(notification).toBeVisible()
  await expectSingleRow(recent.or(notification))
  await expect(page.locator('#attention')).toHaveCount(0)
  await notification.click()
  await expect(page).toHaveURL(/\/app\/jobs\?status=attention$/)
})

test('Recent can retry failed job history without leaving the home page', async ({ page }) => {
  await shell(page, 'dark', 'tr')
  let attempts = 0
  await page.route('**/api/jobs/?*', (route) => {
    if (new URL(route.request().url()).searchParams.get('status') !== 'succeeded')
      return route.fallback()
    attempts++
    if (attempts === 1) return route.fulfill({ status: 503, json: { detail: 'Unavailable' } })
    return route.fulfill({ json: { count: 0, results: [] } })
  })
  await page.goto('/app/home')
  await page.getByRole('button', { name: 'Son etkinlikler' }).click()
  const drawer = page.getByRole('dialog', { name: 'Son etkinlikler' })
  await drawer.getByRole('button', { name: 'Tekrar dene' }).click()
  await expect(drawer.getByText('Yakın zamanda tamamlanan iş yok.')).toBeVisible()
  await expect(page).toHaveURL(/\/app\/home$/)
  expect(attempts).toBe(2)
})

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`Recent opens visited pages and completed jobs in ${theme} at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await shell(page, theme)
    await page.addInitScript(() => {
      localStorage.setItem('quick_commands:7', JSON.stringify(['/home', '/users', '/pdf/split']))
    })
    const job = {
      id: '00000000-0000-4000-8000-000000000182',
      title: 'Conversion result',
      kind: 'media.convert',
      status: 'succeeded',
      result_summary: {},
      output_name: 'converted.png',
      completed_at: '2026-12-25T21:06:00Z',
      attempt: 1,
      max_attempts: 2
    }
    const calls: string[] = []
    await page.route('**/api/jobs/**', (route) => {
      const { pathname, searchParams } = new URL(route.request().url())
      calls.push(searchParams.get('attention') === 'true' ? 'attention' : pathname)
      if (pathname === '/api/jobs/system/')
        return route.fulfill({
          json: {
            available: true,
            active_workers: 1,
            counts: { queued: 3, running: 2, cancel_requested: 1, succeeded: 1 }
          }
        })
      if (pathname === '/api/jobs/' + job.id + '/') return route.fulfill({ json: job })
      const results = searchParams.get('status') === 'succeeded' ? [job] : []
      return route.fulfill({ json: { count: results.length, results } })
    })
    await page.goto('/app/home')
    const recent = page.getByRole('button', { name: 'Recent', exact: true })
    await expect(recent).toBeVisible()
    await expect(
      page.getByText(/Work overview|Integration exceptions|Quick access|My work/)
    ).toHaveCount(0)
    await expect.poll(() => calls).toEqual(['attention'])
    await recent.click()
    await expect(page).toHaveURL(/\/app\/home$/)
    const drawer = page.getByRole('dialog', { name: 'Recent activity' })
    await expect(drawer).toContainText('26.12.2026 00:06')
    expect(calls).toEqual(['attention', '/api/jobs/'])
    await expect(drawer.getByText(/Users|Home/)).toHaveCount(0)
    await drawer.getByRole('button', { name: /Split/i }).click()
    await expect(page).toHaveURL(/\/app\/pdf\/split$/)
    await page.goBack()
    await recent.click()
    await drawer.getByRole('button', { name: job.title }).click()
    await expect(page).toHaveURL('/app/jobs?job=' + job.id)
    await expect(page.getByRole('dialog')).toContainText(job.id)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('heading', { name: 'My Jobs' })).toBeVisible()
    const filters = page.getByRole('radiogroup', { name: 'Filter by job status' })
    const statuses = filters.locator('.job-status-label')
    await expect(statuses.filter({ hasText: 'Completed' })).toHaveText(/Completed\s*1/)
    const request = page.waitForRequest(
      (r) => new URL(r.url()).searchParams.get('status') === 'running,cancel_requested'
    )
    const running = statuses.filter({ hasText: 'In progress' })
    await expect(running).toHaveText(/In progress\s*3/)
    await running.click()
    await request
  })
}

test('home shows only safe assistant tool cards and retains the conversation across navigation', async ({
  page
}) => {
  await shell(page)
  await page.route('**/api/integrations/assistant/chat/', (route) =>
    route.fulfill({
      json: {
        ...reply,
        applications: [
          application,
          { ...application, id: 'bad', path: 'https://example.invalid', title: 'Unsafe' }
        ]
      }
    })
  )
  await page.goto('/app/home')
  const input = page.getByRole('textbox', { name: 'Find a tool or ask the assistant' })
  await input.fill('x'.repeat(4001))
  await expect(page.getByRole('button', { name: 'Send to assistant' })).toBeDisabled()
  await input.fill('How do I split a PDF?')
  await input.press('Enter')
  const log = page.getByRole('log')
  await expect(log.getByRole('button')).toHaveCount(1)
  await log.getByRole('button', { name: 'Open PDF Splitter' }).click()
  await expect(page).toHaveURL(/\/app\/pdf\/split$/)
  await page.goBack()
  await expect(log).toContainText(reply.answer)
  await input.fill('pdf')
  await input.clear()
  await expect(page.getByRole('group', { name: 'Example prompts' })).toBeVisible()
})

function panel(page: Page) {
  return page.getByRole('dialog', { name: 'AW Center Assistant' })
}

async function open(page: Page) {
  await page.getByRole('button', { name: 'Open AW Center Assistant' }).click()
  await expect(panel(page)).toBeVisible()
}

async function ask(page: Page, message = 'Where can I split a PDF?') {
  await page.getByRole('textbox', { name: 'Message to assistant' }).fill(message)
  await page.getByRole('button', { name: 'Send', exact: true }).click()
}

async function noOverflow(page: Page) {
  const dimensions = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth
  }))
  expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
  for (const name of ['Close assistant', 'New chat', 'Send']) {
    const bounds = await page.getByRole('button', { name, exact: true }).boundingBox()
    expect(bounds).not.toBeNull()
    expect(bounds!.x).toBeGreaterThanOrEqual(0)
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(dimensions.width + 1)
    expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(page.viewportSize()!.height + 1)
  }
}

test('lazy shell keeps chat across close, reopen and navigation; logout clears it', async ({
  page
}) => {
  await shell(page)
  let catalogs = 0
  let submitted: unknown
  await page.route('**/api/integrations/assistant/catalog/', async (route) => {
    catalogs += 1
    await route.fulfill({ json: { status: 'configured', applications: [application] } })
  })
  await page.route('**/api/integrations/assistant/chat/', async (route) => {
    expect(route.request().headers()['x-csrftoken']).toBe('assistant-fixture-csrf')
    submitted = route.request().postDataJSON()
    await route.fulfill({ json: reply })
  })
  await page.goto('/app/settings')
  await expect(page.getByRole('button', { name: 'Open AW Center Assistant' })).toBeVisible()
  expect(catalogs).toBe(0)
  await expect(page.getByTestId('assistant-panel')).toHaveCount(0)
  await open(page)
  await ask(page)
  await expect(page.getByRole('article', { name: 'Assistant response' })).toContainText(
    reply.answer
  )
  expect(submitted).toEqual({
    message: 'Where can I split a PDF?',
    history: [],
    current_path: '/settings'
  })
  await expect(page.getByLabel('Application guide sources')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Open guide: PDF Splitter' })).toHaveCount(0)
  await expect(page.getByRole('article', { name: 'Your message' })).toHaveCount(1)
  await page.getByRole('button', { name: 'Open PDF Splitter', exact: true }).click()
  await expect(page).toHaveURL(/\/app\/pdf\/split$/)
  await page.getByRole('button', { name: 'Close assistant' }).click()
  await expect(panel(page)).toHaveCount(0)
  await open(page)
  await expect(page.getByRole('article', { name: 'Assistant response' })).toContainText(
    reply.answer
  )
  expect(catalogs).toBe(1)
  await page.getByRole('button', { name: 'Close assistant' }).click()
  await page.getByRole('button', { name: /Account and settings:/ }).click()
  await expect(page).toHaveURL(/\/app\/settings$/)
  await page.getByRole('button', { name: /log ?out|sign out/i }).click()
  await expect(page).toHaveURL(/\/app\/login/)
  await expect(page.getByRole('button', { name: 'Open AW Center Assistant' })).toHaveCount(0)
  await page.getByPlaceholder('Enter your registration number').fill('u12345')
  await page.getByPlaceholder('Enter your password').fill('fixture-password')
  await page.getByRole('button', { name: 'Login', exact: true }).click()
  await open(page)
  await expect(page.getByRole('article', { name: 'Your message' })).toHaveCount(0)
  await expect(page.getByRole('article', { name: 'Assistant response' })).toHaveCount(0)
  expect(catalogs).toBe(2)
})

test('unconfigured service shows authorized guides without a generated answer', async ({
  page
}) => {
  await shell(page)
  await page.route('**/api/integrations/assistant/catalog/', (route) =>
    route.fulfill({ json: { status: 'unconfigured', applications: [application] } })
  )
  await page.goto('/app/settings')
  await open(page)
  await expect(panel(page)).toContainText('AI service is not configured.')
  await expect(page.getByRole('textbox', { name: 'Message to assistant' })).toBeDisabled()
  await expect(page.getByRole('article', { name: 'Available applications' })).toBeVisible()
  await expect(page.getByRole('article', { name: 'Assistant response' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Open PDF Splitter', exact: true }).click()
  await expect(page).toHaveURL(/\/app\/pdf\/split$/)
})

test('retry repeats the failed request without duplicating the user message', async ({ page }) => {
  await shell(page)
  const requests: unknown[] = []
  await page.route('**/api/integrations/assistant/chat/', async (route) => {
    requests.push(route.request().postDataJSON())
    await route.fulfill(
      requests.length === 1
        ? {
            status: 503,
            json: { detail: 'The AI service is unavailable.', code: 'AI_UNAVAILABLE' }
          }
        : { json: reply }
    )
  })
  await page.goto('/app/settings')
  await open(page)
  await ask(page)
  await expect(page.getByRole('alert')).toContainText('The AI service is unavailable.')
  await page.getByRole('button', { name: 'Resend last message' }).click()
  await expect(page.getByRole('article', { name: 'Assistant response' })).toContainText(
    reply.answer
  )
  await expect(page.getByRole('article', { name: 'Your message' })).toHaveCount(1)
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
})

test('new chat fences a late response and accepts a fresh conversation', async ({ page }) => {
  await shell(page)
  let heldRoute: Route | undefined
  await page.route('**/api/integrations/assistant/chat/', async (route) => {
    heldRoute = route
  })
  await page.goto('/app/settings')
  await open(page)
  await ask(page, 'Old conversation')
  await expect.poll(() => Boolean(heldRoute)).toBe(true)
  await expect(page.getByRole('log')).toHaveAttribute('aria-busy', 'true')
  await page.getByRole('button', { name: 'New chat' }).click()
  await heldRoute!.fulfill({ json: { ...reply, answer: 'Late response from old conversation' } })
  await page.unroute('**/api/integrations/assistant/chat/')
  await ask(page, 'Fresh conversation')
  await expect(page.getByRole('article', { name: 'Assistant response' })).toContainText(
    reply.answer
  )
  await expect(panel(page)).not.toContainText('Late response from old conversation')
  await expect(page.getByRole('article', { name: 'Your message' })).toHaveCount(1)
  await page.getByRole('button', { name: 'New chat' }).click()
  await expect(page.getByRole('article')).toHaveCount(0)
})

test('literal model text cannot execute markup or introduce invalid navigation', async ({
  page
}) => {
  await shell(page)
  const malicious =
    '<img src=x onerror="window.assistantInjected=true"><script>window.assistantInjected=true</script> [Open](https://example.invalid)'
  await page.route('**/api/integrations/assistant/chat/', (route) =>
    route.fulfill({
      json: {
        answer: malicious,
        applications: [
          application,
          ...[
            'https://example.invalid',
            '//example.invalid',
            '/missing-route',
            '/settings?token=fixture'
          ].map((path, index) => ({
            ...application,
            id: `invalid-${index}`,
            title: `Invalid ${index}`,
            path
          }))
        ],
        sources: [{ id: 'invalid-source', title: 'Invalid source', path: 'javascript:alert(1)' }]
      }
    })
  )
  await page.goto('/app/settings')
  await open(page)
  await ask(page)
  const answer = page.getByRole('article', { name: 'Assistant response' })
  await expect(answer).toContainText(malicious)
  await expect(answer.locator('img, script, a')).toHaveCount(0)
  await expect(answer.getByRole('button')).toHaveCount(1)
  expect(await page.evaluate(() => 'assistantInjected' in window)).toBe(false)
  await expect(page).toHaveURL(/\/app\/settings$/)
})

test('keyboard opens, submits, traps focus and Escape restores the shell trigger', async ({
  page
}) => {
  await shell(page)
  await page.goto('/app/settings')
  const trigger = page.getByRole('button', { name: 'Open AW Center Assistant' })
  await trigger.focus()
  await page.keyboard.press('Enter')
  const input = page.getByRole('textbox', { name: 'Message to assistant' })
  await expect(input).toBeFocused()
  await input.fill('Where can I split a PDF?')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('article', { name: 'Assistant response' })).toBeVisible()
  await page.getByRole('button', { name: 'Close assistant' }).focus()
  await page.keyboard.press('Shift+Tab')
  expect(
    await page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]')))
  ).toBe(true)
  await page.keyboard.press('Escape')
  await expect(panel(page)).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('Integration Hub configuration is separate from live availability', async ({ page }) => {
  await shell(page)
  const queries: string[] = []
  await page.route('**/api/integrations/?*', async (route) => {
    queries.push(new URL(route.request().url()).search)
    await route.fulfill({
      json: {
        integrations: [
          {
            id: 'ai-chat',
            name: 'AI Chat Service',
            category: 'external',
            status: 'ready',
            configured: true,
            description: 'Configuration only; no live health probe.',
            capabilities: ['Chat'],
            route: null,
            platform: 'cross-platform'
          }
        ]
      }
    })
  })
  await page.route('**/api/integrations/', async (route) => {
    queries.push('')
    await route.fulfill({
      json: {
        integrations: [
          {
            id: 'ai-chat',
            name: 'AI Chat Service',
            category: 'external',
            status: 'ready',
            configured: true,
            description: 'Configuration only; no live health probe.',
            capabilities: ['Chat'],
            route: null,
            platform: 'cross-platform'
          }
        ]
      }
    })
  })
  await page.goto('/app/integrations')
  const card = page.locator('.integration-card').filter({ hasText: 'AI Chat Service' })
  await expect(card.getByText('Configured', { exact: true })).toBeVisible()
  await expect(card.getByText(/^available$/i)).toHaveCount(0)
  await expect(card.getByRole('button', { name: 'Open', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'Run live checks' }).click()
  await expect.poll(() => queries.length).toBe(2)
  await expect(card.getByText(/^available$/i)).toHaveCount(0)
  await expect(page.getByText(/\d+ \/ \d+ (?:live|available)/i)).toHaveCount(0)
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [375, 1440]) {
    test(`assistant chat layout in ${theme} at ${width}px`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await shell(page, theme)
      await page.goto('/app/settings')
      await open(page)
      await ask(page)
      await expect(page.getByRole('article', { name: 'Assistant response' })).toBeVisible()
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
      await expect(page.locator('.assistant-message').last()).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(24, 24, 28)' : 'rgb(255, 255, 255)'
      )
      await noOverflow(page)
      await page.screenshot({
        path: testInfo.outputPath(`assistant-${theme}-${width}.png`),
        fullPage: true
      })
    })
  }
  test(`assistant landscape in ${theme} respects reduced motion and viewport`, async ({
    page
  }, testInfo) => {
    await page.setViewportSize({ width: 820, height: 390 })
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' })
    await shell(page, theme)
    await page.goto('/app/settings')
    await open(page)
    await ask(page)
    await expect(page.getByRole('article', { name: 'Assistant response' })).toBeVisible()
    await noOverflow(page)
    await page.screenshot({
      path: testInfo.outputPath(`assistant-${theme}-landscape.png`),
      fullPage: true
    })
  })
}

for (const mandatory of [false, true]) {
  test(
    'release note ' + (mandatory ? 'requires acknowledgement' : 'opens only on request'),
    async ({ page }) => {
      await shell(page)
      let acknowledged = false
      await page.route('**/api/releases/release-notes/**', (route) => {
        const path = new URL(route.request().url()).pathname
        if (path.endsWith('/ack')) acknowledged = true
        if (acknowledged || !path.endsWith('/unseen')) return route.fulfill({ status: 204 })
        return route.fulfill({
          json: {
            latest: {
              id: 7,
              version: '7.0',
              title: 'Release highlights',
              requires_ack: mandatory,
              items: [
                {
                  heading: 'Updated search',
                  item_type: 'feature',
                  body_md: 'Search documents as you type.'
                }
              ]
            },
            mark_seen_ids: [7]
          }
        })
      })
      await page.goto('/app/home')
      const dialog = page.getByRole('dialog').filter({ hasText: 'Updated search' })
      if (!mandatory) {
        const details = page.getByRole('button', { name: 'View details', exact: true })
        await expect(details).toBeVisible()
        await expect(dialog).toHaveCount(0)
        await details.click()
      }
      await expect(dialog).toBeVisible()
      await page.keyboard.press('Escape')
      if (mandatory) {
        await expect(dialog).toBeVisible()
        await dialog.getByRole('button', { name: "I've read" }).click()
      }
      await expect(dialog).toBeHidden()
      expect(acknowledged).toBe(mandatory)
    }
  )
}

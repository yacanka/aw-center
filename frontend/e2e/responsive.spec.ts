import { expect, test, type Locator, type Page, type Route } from '@playwright/test'

const viewports = [
  { name: 'phone-320', width: 320, height: 568 },
  { name: 'phone-390', width: 390, height: 844 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'compact-1024', width: 1024, height: 768 },
  { name: 'desktop-1440', width: 1440, height: 900 },
  { name: 'wide-1920', width: 1920, height: 1080 }
]

const protectedRoutes = [
  '/app/home',
  '/app/integrations',
  '/app/jobs',
  '/app/accelerator',
  '/app/accelerator/outlook',
  '/app/task/ecr',
  '/app/settings',
  '/app/compare',
  '/app/compare/excel',
  '/app/compare/word',
  '/app/compare/pdf',
  '/app/pdf/split',
  '/app/doors/scripter',
  '/app/doors/agent',
  '/app/developer/doors',
  '/app/teamcenter/agent',
  '/app/doors/poclinker',
  '/app/media-converter',
  '/app/pptxGallery',
  '/app/users',
  '/app/organization',
  '/app/jira',
  '/app/ddfAssistant',
  '/app/compdocs/home',
  '/app/compdocs/aesa',
  '/app/compdocs/coverpagecreator',
  '/app/compdocs/docAnalyzer',
  '/app/unauthorized'
]

const anonymousSession = { state: 'anonymous', user: null }
const authenticatedSession = {
  state: 'authenticated',
  user: {
    id: 7,
    username: 'responsive-operator',
    email: 'responsive@example.test',
    first_name: 'Responsive',
    last_name: 'Operator',
    is_active: true,
    is_staff: true,
    is_superuser: true,
    permissions: [],
    group_details: []
  }
}

for (const viewport of viewports) {
  test(`layout remains usable at ${viewport.name}`, async ({ page }) => {
    test.setTimeout(120_000)
    await page.setViewportSize({ width: viewport.width, height: viewport.height })

    let authenticated = false
    const pageErrors: string[] = []
    page.on('pageerror', (error) => pageErrors.push(error.message))
    await routeResponsiveApi(page, () => authenticated)

    await page.goto('/app/login')
    await expect(page.getByRole('button', { name: 'Login' })).toBeVisible()
    await expectNoDocumentOverflow(page)
    await expectReadableFields(page)

    await page.getByText('Forgot Password?', { exact: true }).click()
    const resetDialog = page.locator('.n-modal.app-modal')
    await expect(resetDialog).toBeVisible()
    await expect(resetDialog.getByText('Reset Password', { exact: true })).toBeVisible()
    await expectNoElementOverflow(resetDialog.locator('.reset-status .n-tag__content'))
    await expectElementInsideViewport(resetDialog, viewport.width, viewport.height)
    await expectNoDocumentOverflow(page)

    authenticated = true
    for (const path of protectedRoutes) {
      await page.goto(path)
      await expect(page.locator('.protected-shell')).toBeVisible()
      await expectNoDocumentOverflow(page)

      const siderWidth = await page
        .locator('.protected-sider')
        .evaluate((element) => element.getBoundingClientRect().width)
      expect(Math.round(siderWidth), `${path} sider width`).toBe(viewport.width <= 900 ? 64 : 240)
    }

    expect(pageErrors).toEqual([])
  })
}

async function routeResponsiveApi(
  page: Page,
  isAuthenticated: () => boolean,
  theme: 'light' | 'dark' = 'light'
): Promise<void> {
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.fallback()

    if (path === '/api/session/') {
      return json(route, isAuthenticated() ? authenticatedSession : anonymousSession)
    }
    if (path === '/api/users/preferences/') return json(route, { theme, has_particles: false })
    if (path === '/api/tools/compare/presets/') {
      return json(route, {
        presets: [
          {
            id: 'balanced',
            label: 'Balanced',
            description: 'Everyday revision comparisons.',
            equal_ratio: 0.92,
            weak_equal_ratio: 0.7
          }
        ],
        default: 'balanced'
      })
    }
    if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    if (path === '/api/projects/') {
      return json(route, [
        {
          slug: 'aesa',
          name: 'AESA',
          capabilities: ['compliance', 'organization', 'jira'],
          roles: { compliance: 'manager', organization: 'manager', jira: 'publisher' }
        }
      ])
    }
    if (path.endsWith('/compliance-documents/fields/')) {
      return json(route, {
        schema_version: 5,
        project: 'aesa',
        fields: [
          {
            key: 'document_name',
            label: 'Document Name',
            required: true,
            read_only: false,
            visible: true
          },
          { key: 'status', label: 'Status', required: false, read_only: false, visible: true }
        ]
      })
    }
    if (path.endsWith('/system/')) {
      return json(route, { available: false, active_workers: 0, counts: {} })
    }
    if (path === '/api/attention/') {
      return json(route, { items: [], summary: { total: 0, critical: 0, warning: 0 } })
    }
    if (path === '/api/integrations/') return json(route, { integrations: [] })
    if (path === '/api/integrations/jira/session/') {
      return json(route, { state: 'disconnected', expires_at: null })
    }
    if (path === '/api/workflows/recipes/') {
      const translation = { sequence: 1, kind: 'word.translate', label: 'Translate document' }
      const word = {
        input: { accept: ['.docx'] },
        parameters: [
          {
            name: 'translate_type',
            label: 'Translation direction',
            required: true,
            options: [
              { value: 'en2tr', label: 'English → Turkish' },
              { value: 'tr2en', label: 'Turkish → English' }
            ]
          }
        ]
      }
      return json(route, [
        { ...word, id: 'translate-only', title: 'Translate a Word document', steps: [translation] },
        {
          ...word,
          id: 'translate-and-analyze',
          title: 'Translate and analyze a Word document',
          steps: [
            translation,
            { sequence: 2, kind: 'word.analyze', label: 'Analyze translated document' }
          ]
        }
      ])
    }
    if (path.includes('/integrations/') && path.endsWith('/status/')) {
      return json(route, {
        configured: true,
        available: true,
        active_workers: 1,
        transport: 'windows-worker',
        auth_mode: 'service_account',
        service_root: 'https://integration.example.test',
        tls_verification_enabled: true
      })
    }

    return json(route, { count: 0, next: null, previous: null, results: [] })
  })
}

async function expectNoDocumentOverflow(page: Page): Promise<void> {
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth
  }))
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth + 1)
}

async function expectNoElementOverflow(locator: Locator): Promise<void> {
  const dimensions = await locator.evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth
  }))
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth + 1)
}

async function expectReadableFields(page: Page): Promise<void> {
  const widths = await page.locator('input:not([type="file"])').evaluateAll((elements) =>
    elements
      .filter((element) => {
        const rect = element.getBoundingClientRect()
        const style = window.getComputedStyle(element)
        return rect.width > 0 && rect.height > 0 && style.visibility !== 'hidden'
      })
      .map((element) => element.getBoundingClientRect().width)
  )
  expect(widths.length).toBeGreaterThan(0)
  expect(Math.min(...widths)).toBeGreaterThanOrEqual(180)
}

async function expectElementInsideViewport(
  locator: Locator,
  viewportWidth: number,
  viewportHeight: number
): Promise<void> {
  const rect = await locator.evaluate((element) => {
    const bounds = element.getBoundingClientRect()
    return {
      left: bounds.left,
      top: bounds.top,
      right: bounds.right,
      bottom: bounds.bottom
    }
  })
  expect(rect.left).toBeGreaterThanOrEqual(0)
  expect(rect.top).toBeGreaterThanOrEqual(0)
  expect(rect.right).toBeLessThanOrEqual(viewportWidth)
  expect(rect.bottom).toBeLessThanOrEqual(viewportHeight)
}

async function json(route: Route, body: unknown): Promise<void> {
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(body)
  })
}

test('Accelerator can add analysis to the selected Word translation', async ({ page }) => {
  await routeResponsiveApi(page, () => true)
  await page.goto('/app/accelerator')
  await page.locator('input[type=file]').setInputFiles({
    name: 'report.DOCX',
    mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: Buffer.from('document for analysis')
  })
  const field = (name: string) =>
    page.locator('.n-form-item').filter({ hasText: name }).locator('.n-base-selection')
  await field('Translation direction').click()
  await page.getByText('English → Turkish', { exact: true }).click()
  await field('Automation recipe').click()
  await page.getByText('Translate and analyze a Word document', { exact: true }).click()
  await expect(page.getByText('2. Analyze translated document', { exact: true })).toBeVisible()
  await page.route('**/api/workflows/', (route) =>
    route.fulfill({
      status: 201,
      json: {
        total_steps: 2,
        steps: [
          {
            kind: 'word.translate',
            job: {
              id: 'first-step',
              title: 'Translate report.DOCX',
              status: 'queued',
              progress: 0,
              attempt: 1,
              max_attempts: 1
            }
          },
          { kind: 'word.analyze', job: null }
        ]
      }
    })
  )
  const submission = page.waitForRequest('**/api/workflows/')
  await page.getByRole('button', { name: 'Start workflow' }).click()
  const body = (await submission).postData()
  expect(body).toContain('translate-and-analyze')
  expect(body).toContain('document for analysis')
  expect(body).toContain('en2tr')
  await expect(page).toHaveURL(/\/app\/accelerator\?translation_job=first-step$/)
  await expect(page.getByText('Waiting for a worker.')).toBeVisible()
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [320, 1440]) {
    test(`translation stays in Workflow Accelerator in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      let authenticated = false
      await routeResponsiveApi(page, () => authenticated, theme)

      const job = {
        id: 'example-translation',
        kind: 'word.translate',
        title: 'Translate draft.docx',
        status: 'succeeded',
        progress: 100,
        attempt: 1,
        max_attempts: 1,
        output_name: 'translated-draft.docx',
        download_url: '/api/jobs/example-translation/download/'
      }
      await page.route('**/api/workflows/', (route) => {
        expect(route.request().method()).toBe('POST')
        expect(route.request().postData()).toContain('draft.docx')
        expect(route.request().postData()).toContain('tr2en')
        expect(route.request().postData()).toContain('translate-only')
        return route.fulfill({
          status: 201,
          json: {
            total_steps: 1,
            steps: [
              {
                kind: 'word.translate',
                job: { ...job, status: 'queued', progress: 0, download_url: null }
              }
            ]
          }
        })
      })
      await page.route('**/api/jobs/example-translation/', (route) => json(route, job))
      await page.route('**/api/jobs/example-translation/download/', (route) =>
        route.fulfill({ contentType: 'application/octet-stream', body: 'translated document' })
      )

      await page.goto('/app/accelerator/translator')
      await expect(page).toHaveURL(/\/app\/login\?redirect=/)
      authenticated = true
      await page.goto('/app/accelerator')
      await expect(
        page.getByRole('heading', { name: 'Workflow Accelerator', level: 2, exact: true })
      ).toBeVisible()
      await expect(page.getByRole('link', { name: 'Translator', exact: true })).toHaveCount(0)
      await expect(page.locator('input[type=file]')).toHaveCount(1)
      await page.locator('input[type=file]').setInputFiles({
        name: 'draft.docx',
        mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        buffer: Buffer.from('test file')
      })
      await page
        .locator('.n-form-item')
        .filter({ hasText: 'Translation direction' })
        .locator('.n-base-selection')
        .click()
      await page.getByText('Turkish → English', { exact: true }).click()

      await page.getByRole('link', { name: 'Outlook Task', exact: true }).click()
      await expect(page.getByText('Upload MSG file and Parse', { exact: true })).toBeVisible()
      await page.goBack()
      const queue = page.getByRole('button', { name: 'Start workflow' })
      await expect(queue).toBeEnabled()
      await queue.click()
      await expect(page).toHaveURL(/\/app\/accelerator\?translation_job=example-translation$/)
      const download = page.waitForEvent('download')
      await page.getByRole('button', { name: 'Download result' }).click()
      expect((await download).suggestedFilename()).toBe('translated-draft.docx')
      await expectNoDocumentOverflow(page)

      await page.goto('/app/translator?translation_job=example-translation')
      await expect(page).toHaveURL(/\/app\/accelerator\?translation_job=example-translation$/)
      await expect(page.getByRole('button', { name: 'Download result' })).toBeVisible()
    })

    test(`shell scrolling and install prompt in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 568 })
      await routeResponsiveApi(page, () => true, theme)
      await page.goto('/app/home')
      const account = page.getByRole('button', { name: /^Account and settings:/ })
      await expect(account).toBeVisible()
      await expect(
        page.locator('.sider-navigation').getByText('Settings', { exact: true })
      ).toHaveCount(0)
      await account.click()
      await expect(page).toHaveURL(/\/app\/settings$/)
      await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
      await expect(page.locator('.n-dropdown-menu')).toHaveCount(0)

      const sider = page.locator('.protected-sider')
      const footer = page.locator('.protected-footer')
      const beforeSider = await sider.boundingBox()
      const beforeFooter = await footer.boundingBox()
      const beforeAccount = await account.boundingBox()
      const scroll = page.locator('.protected-scroll')
      await scroll.evaluate((element) => {
        element.scrollTop = element.scrollHeight
      })
      await expect.poll(() => scroll.evaluate((element) => element.scrollTop)).toBeGreaterThan(0)
      expect(await sider.boundingBox()).toEqual(beforeSider)
      expect(await footer.boundingBox()).toEqual(beforeFooter)
      expect(await account.boundingBox()).toEqual(beforeAccount)
      expect(await page.evaluate(() => window.scrollY)).toBe(0)
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(568)
      await expectElementInsideViewport(footer, width, 568)
      await expectNoDocumentOverflow(page)
      await scroll.evaluate((element) => {
        element.scrollTop = 0
      })

      await page.evaluate(() => {
        const event = new Event('beforeinstallprompt', { cancelable: true })
        Object.assign(event, { prompt: async () => ({ outcome: 'accepted' }) })
        window.dispatchEvent(event)
      })
      const prompt = page.locator('.pwa-install-prompt')
      const dismiss = page.getByRole('button', { name: 'Dismiss install suggestion' })
      const installIcon = prompt.locator('.pwa-install-icon')
      const expectDismissAligned = async () => {
        const button = (await dismiss.boundingBox())!
        const icon = (await installIcon.boundingBox())!
        const glyph = (await dismiss.locator('svg').boundingBox())!
        expect(button.y + button.height / 2).toBeCloseTo(icon.y + icon.height / 2, 0)
        expect(glyph.y + glyph.height / 2).toBeCloseTo(button.y + button.height / 2, 0)
      }
      await expect(prompt).toBeVisible()
      await expect(prompt).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(72, 72, 78)' : 'rgb(255, 255, 255)'
      )
      await expectElementInsideViewport(prompt, width, 568)
      await expectElementInsideViewport(dismiss, width, 568)
      await expect(dismiss.locator('svg')).toBeVisible()
      await expectDismissAligned()
      await expectNoElementOverflow(prompt)
      await page.screenshot({ path: `test-results/shell-${theme}-${width}.png` })
      await dismiss.click()
      await expect(prompt).toHaveCount(0)
      await page.evaluate(() =>
        window.dispatchEvent(new Event('beforeinstallprompt', { cancelable: true }))
      )
      await page.getByRole('button', { name: 'Install app', exact: true }).click()
      await expect(prompt.getByText(/installation window could not be opened/)).toBeVisible()
      await expectElementInsideViewport(dismiss, width, 568)
      await expectDismissAligned()
      await dismiss.click()
      await expect(prompt).toHaveCount(0)
    })
  }
}

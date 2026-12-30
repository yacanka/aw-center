import { expect, test, type Page, type Route } from '@playwright/test'
import { dashboardRiskPage, dashboardSummary } from '../fixtures/compdocDashboard.fixtures'

const unresolvedComponents = new WeakMap<Page, string[]>()
const pageErrors = new WeakMap<Page, string[]>()

test.beforeEach(async ({ page }) => {
  const warnings: string[] = []
  const errors: string[] = []
  unresolvedComponents.set(page, warnings)
  pageErrors.set(page, errors)
  page.on('console', (message) => {
    if (message.text().includes('Failed to resolve component')) warnings.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
})

test.afterEach(async ({ page }) => {
  expect(unresolvedComponents.get(page) || []).toEqual([])
  expect(pageErrors.get(page) || []).toEqual([])
})

const anonymousSession = { state: 'anonymous', user: null }
const authenticatedSession = {
  state: 'authenticated',
  user: {
    id: 7,
    username: 'operator',
    email: 'operator@example.test',
    first_name: 'Test',
    last_name: 'Operator',
    is_staff: false,
    is_superuser: false,
    permissions: []
  }
}

test('protected deep link waits for session bootstrap and redirects anonymously', async ({
  page
}) => {
  await routeSessionBootstrap(page)

  await page.goto('/app/jobs')

  await expect(page).toHaveURL(/\/app\/login\?redirect=\/jobs$/)
  await expect(page.getByRole('button', { name: 'Login' })).toBeVisible()
})

test('password reset capability is consumed from the fragment and immediately scrubbed', async ({
  page
}) => {
  await routeSessionBootstrap(page)

  await page.goto('/app/login#uid=MQ&token=client-only-capability')

  await expect(page).toHaveURL(/\/app\/login$/)
  await expect(page.getByText('Set new password')).toBeVisible()
  expect(await page.evaluate(() => window.location.hash)).toBe('')
})

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`login error shows inline guidance without references in ${theme} mode`, async ({
    page
  }) => {
    await page.emulateMedia({ colorScheme: theme })
    await page.setViewportSize({ width, height: 850 })
    const hint = 'Check Caps Lock and enter your registration number again.'
    await page.route('**/api/session/', (route) => {
      if (route.request().method() === 'GET') {
        return json(route, anonymousSession, {
          'set-cookie': 'csrftoken=playwright-csrf; Path=/; SameSite=Lax'
        })
      }
      return route.fulfill({
        status: 403,
        json: {
          code: 'AUTHENTICATION_FAILED',
          detail: 'Invalid username or password.',
          request_id: 'hidden-login-request',
          recovery_hint: hint
        }
      })
    })
    await page.goto('/app/login')
    await page.getByPlaceholder('Enter your registration number').fill('u12345')
    await page.getByPlaceholder('Enter your password').fill('invalid-example')
    await page.getByRole('button', { name: 'Login' }).click()
    const box = page.locator('.n-notification')
    await expect(box).toContainText('Invalid username or password.')
    await expect(box).toContainText('Invalid username or password. ' + hint)
    await expect(box).not.toContainText(/Reference|hidden-login-request|Next step/)
    await expect(box.locator('.error-feedback')).toBeInViewport({ ratio: 1 })
  })
}

test('an unreadable login response explains the gateway timeout without showing server text', async ({
  page
}) => {
  await page.route('**/api/session/', (route) =>
    route.request().method() === 'GET'
      ? json(route, anonymousSession, {
          'set-cookie': 'csrftoken=playwright-csrf; Path=/; SameSite=Lax'
        })
      : route.fulfill({
          status: 504,
          contentType: 'text/html',
          body: '<p>private-gateway-marker</p>'
        })
  )
  await page.goto('/app/login')
  await page.getByPlaceholder('Enter your registration number').fill('u12345')
  await page.getByPlaceholder('Enter your password').fill('example-password')
  await page.getByRole('button', { name: 'Login' }).click()
  const box = page.locator('.n-notification')
  await expect(box).toContainText('The gateway timed out')
  await expect(box).toContainText('Reload AW Center to check whether you are signed in.')
  await expect(box).not.toContainText(/Reference|private-gateway-marker/)
})

test('a reset error keeps its next step and close button on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 })
  await routeSessionBootstrap(page)
  const hint =
    'Return to the login page, request a new reset link and open only the most recent email.'
  await page.route('**/api/users/password-reset/confirm/', (route) =>
    route.fulfill({
      status: 400,
      json: {
        detail: 'Token is invalid or has expired.',
        code: 'VALIDATION_ERROR',
        recovery_hint: hint,
        request_id: 'hidden-reset-request'
      }
    })
  )
  await page.goto('/app/login#uid=MQ&token=expired-example')
  await page.getByPlaceholder('Enter your new password', { exact: true }).fill('fixture-example')
  await page.getByPlaceholder('Enter your new password again').fill('fixture-example')
  await page.getByRole('button', { name: 'Update' }).click()
  const box = page.locator('.n-message')
  await expect(box).toContainText('Token is invalid or has expired.')
  await expect(box).toContainText(hint)
  await expect(box).not.toContainText(/Reference|hidden-reset-request/)
  await expect(box).toBeInViewport({ ratio: 1 })
  await box.locator('.n-message__close').click()
  await expect(box).toHaveCount(0)
})

test('login sends Django CSRF and enters the protected shell', async ({ page }) => {
  let submittedCsrf = ''
  let authenticated = false
  await page.route('**/api/session/', async (route) => {
    if (route.request().method() === 'GET') {
      return json(route, authenticated ? authenticatedSession : anonymousSession, {
        'set-cookie': 'csrftoken=playwright-csrf; Path=/; SameSite=Lax'
      })
    }
    if (route.request().method() !== 'POST') return route.fallback()
    submittedCsrf = route.request().headers()['x-csrftoken'] || ''
    authenticated = true
    await json(route, authenticatedSession)
  })
  await page.route('**/api/users/preferences/', (route) => json(route, {}))
  await page.route('**/api/projects/**', (route) => json(route, []))
  await page.route('**/api/releases/**', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/jobs/**', (route) => {
    const response = new URL(route.request().url()).pathname.endsWith('/system/')
      ? { available: false, active_workers: 0, counts: {} }
      : { count: 0, next: null, previous: null, results: [] }
    return json(route, response)
  })

  await page.goto('/app/login?redirect=/jobs')
  await page.getByPlaceholder('Enter your registration number').fill('u12345')
  await page.getByPlaceholder('Enter your password').fill('runtime-only-password')
  await page.getByRole('button', { name: 'Login' }).click()

  await expect(page).toHaveURL(/\/app\/jobs$/)
  expect(submittedCsrf).toBe('playwright-csrf')
})

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`Dashboard User signs in to the certification workspace in ${theme} at ${width}px`, async ({
    page
  }) => {
    let authenticated = false
    const unrelatedRequests: string[] = []
    await page.setViewportSize({ width, height: 850 })
    await page.context().route('**/api/**', async (route) => {
      const path = new URL(route.request().url()).pathname
      switch (path) {
        case '/api/session/': {
          const method = route.request().method()
          if (method === 'POST') authenticated = true
          if (method === 'DELETE') {
            authenticated = false
            return route.fulfill({ status: 204 })
          }
          return json(
            route,
            authenticated
              ? {
                  ...authenticatedSession,
                  user: { ...authenticatedSession.user, dashboard_only: true }
                }
              : anonymousSession
          )
        }
        case '/api/users/preferences/':
          return json(route, { theme })
        case '/api/projects/':
          return json(route, [
            {
              slug: 'mmu',
              name: 'MMU',
              selection: { order: 0, label: 'MMU', group: null },
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'viewer', organization: null, jira: null }
            }
          ])
        case '/api/projects/mmu/compliance-documents/dashboard/':
          return json(route, dashboardSummary('mmu'))
        case '/api/projects/mmu/compliance-documents/dashboard/risks/':
          return json(route, dashboardRiskPage(dashboardSummary('mmu').risk.priorities))
        case '/api/jobs/dashboard-cover/':
          return json(route, {
            ...completedJob(),
            id: 'dashboard-cover',
            kind: 'excel.cover_pages',
            title: 'Cover pages',
            message: 'Cover pages created.',
            output_name: 'covers.zip',
            download_url: '/api/jobs/dashboard-cover/download/'
          })
        case '/api/jobs/dashboard-cover/download/':
          return route.fulfill({ contentType: 'application/zip', body: 'private cover pages' })
        default:
          unrelatedRequests.push(path)
          return route.fulfill({ status: 403, json: { detail: 'Dashboard access only.' } })
      }
    })

    await page.goto('/app/login?redirect=/jobs')
    await page.getByRole('textbox', { name: 'Username' }).fill('u12345')
    await page.getByLabel('Password', { exact: true }).fill('fixture-password')
    await page.getByRole('button', { name: 'Login', exact: true }).click()

    await expect(page).toHaveURL('/app/compdocs/mmu/dashboard')
    await expect(page.getByRole('heading', { name: 'MMU · Certification Dashboard' })).toBeVisible()
    await page.getByRole('link', { name: 'Proje seçimi' }).click()
    await expect(page).toHaveURL('/app/compdocs/home?picker=1')
    await expect(page.getByRole('heading', { name: 'Certification Dashboard' })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    await expect(page.locator('.protected-sider')).toHaveCount(0)
    await expect(
      page.getByRole('button', { name: /Quick command|Open AW Center Assistant/ })
    ).toHaveCount(0)
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1
      )
    ).toBe(true)
    await page.getByRole('link', { name: 'MMU', exact: true }).click()
    await expect(page).toHaveURL('/app/compdocs/mmu/dashboard')
    await expect(page.getByText('Panel breakdown', { exact: true })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    expect(page.context().pages()).toHaveLength(1)

    await expect(page.getByRole('link', { name: 'Doc Analyzer' })).toHaveCount(0)
    await page.goto('/app/compdocs/coverpagecreator?cover_page_job=dashboard-cover')
    await expect(page.getByRole('button', { name: 'Kapak ayarları' })).toHaveCount(0)
    const [coverDownload] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Download result' }).click()
    ])
    expect(coverDownload.suggestedFilename()).toBe('covers.zip')
    await expect(page.getByText('Job Center', { exact: false })).toHaveCount(0)

    await page.goto('/app/jobs')
    await expect(page).toHaveURL('/app/compdocs/mmu/dashboard')
    await page.getByRole('button', { name: 'Çıkış yap' }).click()
    await expect(page).toHaveURL('/app/login')
    expect(unrelatedRequests).toEqual([])
  })
}

test('login rejects usernames outside the six-character format', async ({ page }) => {
  let loginRequests = 0
  await routeSessionBootstrap(page)
  await page.route('**/api/session/', async (route) => {
    if (route.request().method() === 'POST') loginRequests += 1
    await route.fallback()
  })

  await page.goto('/app/login')
  await page.getByPlaceholder('Enter your registration number').fill('operator')
  await page.getByPlaceholder('Enter your password').fill('fixture-password')
  await page.getByRole('button', { name: 'Login' }).click()

  await expect(
    page.getByText('Use one letter followed by exactly five digits', { exact: false })
  ).toBeVisible()
  expect(loginRequests).toBe(0)
})

test('invitation registration validates username and password length before submitting', async ({
  page
}) => {
  let acceptanceRequests = 0
  await routeSessionBootstrap(page)
  await page.route('**/api/users/invitations/inspect/', (route) =>
    json(route, { email: 'invitee@example.test', expires_at: '2099-01-01T00:00:00Z' })
  )
  await page.route('**/api/users/invitations/accept/', (route) => {
    acceptanceRequests += 1
    return json(route, { detail: 'Account created.' })
  })

  await page.goto('/app/invite#fixture-token')
  await page.getByPlaceholder('U12345').fill('123456')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(
    page.getByText('Use one letter followed by exactly five digits', { exact: false })
  ).toBeVisible()
  expect(acceptanceRequests).toBe(0)

  await page.getByPlaceholder('U12345').fill('Ç12345')
  await page.locator('.n-form-item').nth(2).locator('input').fill('Invited')
  await page.locator('.n-form-item').nth(3).locator('input').fill('User')
  const passwords = page.locator('input[type="password"]')
  for (const [value, message] of [
    ['1234567', 'Enter at least 8 characters.'],
    ['a'.repeat(129), 'Enter at most 128 characters.']
  ]) {
    await passwords.first().fill(value)
    await passwords.last().fill(value)
    await page.getByRole('button', { name: 'Create account' }).click()
    await expect(page.getByText(message, { exact: true })).toBeVisible()
    expect(acceptanceRequests).toBe(0)
  }
  await passwords.first().fill('12345678')
  await passwords.last().fill('12345678')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect.poll(() => acceptanceRequests).toBe(1)
})

test('media previews the default output and downloads only the newly requested result', async ({
  page
}) => {
  await routeAuthenticatedShell(page)
  let uploads = 0
  let downloads = 0
  let previews = 0
  await page.route('**/api/tools/media/preview/', (route) => {
    previews++
    expect(route.request().postDataBuffer()?.toString()).toContain('picture.jpg')
    return json(route, { estimated_bytes: 256, duration_seconds: null, method: 'estimate' })
  })
  const result = {
    ...completedJob(),
    id: 'media-test',
    kind: 'media.convert',
    title: 'Convert media',
    output_name: 'picture.png',
    download_url: '/api/jobs/media-test/download/'
  }
  await page.route('**/api/tools/media/jobs/', (route) => {
    uploads++
    const body = route.request().postDataBuffer()?.toString()
    expect(body).toContain('png')
    expect(body).not.toContain('bitrate_kbps')
    return json(route, result)
  })
  await page.route('**/api/jobs/media-test/', (route) => json(route, result))
  await page.route('**/api/jobs/media-test/download/', (route) => {
    downloads++
    return route.fulfill({ contentType: 'application/octet-stream', body: 'picture' })
  })
  await page.goto('/app/media-converter')
  const file = page.locator('input[type=file]')
  await file.setInputFiles({
    name: 'picture.jpg',
    mimeType: 'image/jpeg',
    buffer: Buffer.from('image')
  })
  await expect(page.locator('.n-select')).toContainText('PNG')
  await expect(page.getByText('Output preview')).toBeVisible()
  expect(previews).toBe(1)
  expect(uploads).toBe(0)
  const output = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Convert and download' }).click()
  expect((await output).suggestedFilename()).toBe('picture.png')
  await page.reload()
  await expect(page.getByRole('button', { name: 'Download result' })).toBeVisible()
  expect([uploads, downloads]).toEqual([1, 1])
})

test('presentation upload queues one idempotent job and downloads its private result', async ({
  page
}) => {
  await routeAuthenticatedShell(page)
  let artifactRequested = false
  let uploadCount = 0
  await page.route('**/api/tools/presentations/presentations/**', async (route) => {
    const request = route.request()
    if (request.method() === 'POST' && request.url().endsWith('/upload/')) {
      expect(request.headers()['idempotency-key']).toBeTruthy()
      expect(request.postDataBuffer()?.toString()).toMatch(/name="title"\r\n\r\nreviewed\r\n/)
      uploadCount++
      return json(route, completedJob())
    }
    return json(route, { count: 0, next: null, previous: null, results: [] })
  })
  await page.route('**/api/jobs/job-presentation/download/', async (route) => {
    artifactRequested = true
    await route.fulfill({
      status: 200,
      contentType: 'application/octet-stream',
      body: 'verified-artifact'
    })
  })

  await page.goto('/app/pptxGallery')
  await page.getByRole('button', { name: 'Upload presentation' }).click()
  await expect(page.getByRole('button', { name: 'Upload and convert' })).toHaveCount(0)
  await page.getByText('Choose a PPTX file or drop it here').evaluate((target) => {
    const file = new File(['mocked-presentation'], 'reviewed.pptx')
    const event = new Event('drop', { bubbles: true, cancelable: true })
    const entry = {
      isFile: true,
      fullPath: '/reviewed.pptx',
      file: (receive: (value: File) => void) => receive(file)
    }
    Object.defineProperty(event, 'dataTransfer', {
      value: { items: [{ webkitGetAsEntry: () => entry }] }
    })
    target.dispatchEvent(event)
  })
  await expect.poll(() => uploadCount).toBe(1)
  await page.getByRole('button', { name: 'Download result' }).click()
  await expect.poll(() => artifactRequested).toBe(true)
  expect(uploadCount).toBe(1)
})

for (const width of [390, 1440]) {
  for (const theme of ['light', 'dark'] as const) {
    test(`presentation gallery previews individual slides in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await routeAuthenticatedShell(page)
      await page.route('**/api/users/preferences/', (route) =>
        json(route, { theme, has_particles: false })
      )
      const deck = {
        id: 1,
        title: 'Flight review',
        status: 'ready',
        created_at: '2026-12-08T21:30:00Z',
        slide_count: 2,
        cover_url: '/api/gallery-test/thumb-1'
      }
      const slides = [1, 2].map((index) => ({
        id: index,
        index,
        image_url: '/api/gallery-test/slide-' + index,
        thumb_url: '/api/gallery-test/thumb-' + index,
        updated_at: deck.created_at
      }))
      await page.route('**/api/tools/presentations/presentations/**', (route) =>
        json(
          route,
          new URL(route.request().url()).pathname.endsWith('/1/')
            ? { ...deck, slides }
            : { count: 1, results: [deck], next: null, previous: null }
        )
      )
      const images: string[] = []
      await page.route('**/api/gallery-test/**', (route) => {
        images.push(new URL(route.request().url()).pathname)
        return route.fulfill({
          contentType: 'image/png',
          body: Buffer.from(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aTRkAAAAASUVORK5CYII=',
            'base64'
          )
        })
      })
      await page.goto('/app/pptxGallery')
      await expect(page.getByText('09.12.2026')).toBeVisible()
      await page.getByRole('button', { name: 'Open Flight review' }).click()
      const dialog = page.getByRole('dialog')
      await expect(dialog.getByAltText('Flight review, slide 1')).toBeVisible()
      expect(images).not.toContain('/api/gallery-test/slide-2')
      const chooser = page.waitForEvent('filechooser')
      await dialog.getByText('Choose or drop an image to preview').click()
      await (
        await chooser
      ).setFiles({
        name: 'test.png',
        mimeType: 'image/png',
        buffer: Buffer.from(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aTRkAAAAASUVORK5CYII=',
          'base64'
        )
      })
      await expect(dialog.getByRole('button', { name: 'Replace image on slide 1' })).toBeVisible()
      await expect(dialog.getByAltText('Flight review, slide 1')).toHaveAttribute('src', /^blob:/)
      await dialog.getByRole('button', { name: 'Go to slide 2' }).click()
      await expect(dialog.getByRole('button', { name: /Replace image on slide/ })).toHaveCount(0)
      await expect(dialog.getByAltText('Flight review, slide 2')).toBeVisible()
      await page.keyboard.press('ArrowLeft')
      await expect(dialog.getByText('1 of 2')).toBeVisible()
      await dialog.getByRole('button', { name: 'Delete slide', exact: true }).click()
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width
      )
      await page.keyboard.press('Escape')
      await expect(dialog).toHaveCount(0)
    })
  }
}

test('PoC Linker queues a durable preview and renders the verified result', async ({ page }) => {
  await routeAuthenticatedShell(page)
  await page.route('**/api/integrations/doors/status/', (route) =>
    json(route, {
      configured: true,
      available: true,
      active_workers: 1,
      transport: 'windows-worker'
    })
  )

  let queuedInput: unknown = null
  await page.route('**/api/integrations/doors/requirement-link-jobs/', async (route) => {
    expect(route.request().headers()['idempotency-key']).toBeTruthy()
    queuedInput = route.request().postDataJSON()
    await json(route, completedLinkerJob())
  })
  await page.route('**/api/jobs/job-poc-linker/download/', (route) =>
    json(route, {
      type: 'doors_requirement_linker',
      schema_version: 1,
      mode: 'preview',
      direction: 'ref2tar',
      summary: {
        reference_objects: 2,
        groups: 1,
        candidates: 2,
        matched_targets: 1,
        missing_targets: 0,
        created_links: 0,
        existing_links: 0
      },
      groups: [{ poc: 'POC-001', requirements: ['REQ-1', 'REQ-2'], target_found: true }],
      missing_targets: []
    })
  )

  await page.goto('/app/doors/poclinker')
  await page.getByPlaceholder('/Project/Reference Module').fill('/Project/Reference')
  await page.getByPlaceholder('/Project/Target Module').fill('/Project/Target')
  await page.getByPlaceholder('/Project/Links').fill('/Project/Links')
  await page.getByPlaceholder('PoC List').fill('PoC List')
  await page.getByPlaceholder('Requirement').fill('Requirement')
  await page.getByPlaceholder('PoC Info').fill('PoC Info')
  await page.getByRole('button', { name: 'Queue preview' }).click()

  await expect
    .poll(() => queuedInput)
    .toEqual({
      ref_module_name: '/Project/Reference',
      target_module_name: '/Project/Target',
      link_module_name: '/Project/Links',
      ref_attr_poc: 'PoC List',
      ref_attr_req: 'Requirement',
      target_attr_poc: 'PoC Info',
      start_index: 0,
      text_length: -1,
      direction: 'ref2tar',
      activeness: false
    })
  await expect(page.getByText('POC-001', { exact: true })).toBeVisible()
  await page.getByText('POC-001', { exact: true }).click()
  await expect(page.getByText('REQ-1', { exact: true })).toBeVisible()
  await expect(page.getByText('Target found', { exact: true })).toBeVisible()
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`fixed compliance fields for Excel and DOORS in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await routeAuthenticatedShell(page)
      await routeComplianceImportProject(page, 'editor')
      await page.route('**/api/users/preferences/', (route) =>
        json(route, { theme, language: 'tr', has_particles: false })
      )
      const imports = '**/api/projects/aesa/compliance-documents/imports/'
      const module_path = '/Demo/Sertifikasyon/Belgeler'
      const base = importPreview('reviewed', 1)
      const preview = {
        ...base,
        invalid_documents: [],
        rejected_count: 0,
        warning_count: 0,
        warnings: [],
        panel_changes: [],
        unchanged_count: 3
      }
      const calls: string[] = []
      await page.route(imports + 'preview/', (route) => {
        calls.push(route.request().postData() || '')
        return json(route, preview)
      })
      await page.route(imports + 'confirm/', (route) => {
        calls.push(route.request().postData() || '')
        return json(route, { ...preview, status: 'success' })
      })
      await page.route(imports + 'doors/settings/', (route) =>
        json(route, { default_module_path: module_path })
      )
      let moduleLoads = 0
      await page.route('**/api/integrations/doors/module-export-jobs/', (route) => {
        moduleLoads++
        return json(route, { id: 'test-module', status: 'succeeded', progress: 100 })
      })
      await page.route(imports + 'doors/sources/test-module/', (route) =>
        json(route, {
          module_path,
          row_count: 4,
          columns: ['Doc Title', 'Other', 'Vendor'],
          column_summaries: {
            'Doc Title': { populated_count: 4, examples: ['Uçuş Test Planı'] },
            Other: { populated_count: 0, examples: [] },
            Vendor: { populated_count: 2, examples: ['Demo'] }
          },
          default_mapping: { Vendor: 'company' },
          target_fields: base.target_fields
        })
      )
      const doorsRequests: Record<string, unknown>[] = []
      for (const action of ['preview', 'confirm']) {
        await page.route(imports + 'doors/' + action + '/', (route) => {
          doorsRequests.push(route.request().postDataJSON())
          return json(route, { ...preview, status: 'success', module_path })
        })
      }
      await page.goto('/app/compdocs/aesa')
      const open = page.getByRole('button', { name: 'İçe aktar', exact: true })
      await open.click()
      await page.getByRole('menuitem', { name: 'Excel’den içe aktar' }).click()
      await page.locator('input[type="file"]').setInputFiles({
        name: 'Belgeler.xlsx',
        mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        buffer: Buffer.from('test')
      })
      await expect(page.getByRole('button', { name: 'Yükle ve incele' })).toHaveCount(0)
      const row = page.locator('.mapping-table tbody tr').first()
      const select = async (name: string) => {
        await row.locator('.n-select').click()
        await page.locator('.n-base-select-option:visible').filter({ hasText: name }).click()
      }
      const validate = page.getByRole('button', { name: 'Doğrula ve önizle' })
      const confirm = page.getByRole('button', { name: '1 belgeyi içe aktar' })
      await expect(row).toContainText('Document Name *')
      await select('Legacy title')
      await expect(row.locator('.n-select')).toContainText('Legacy title')
      await validate.click()
      await confirm.click()
      await expect(page.locator('.transfer-steps')).toHaveCount(0)
      expect(calls).toHaveLength(3)
      for (const body of calls.slice(1)) expect(body).toContain('{"Legacy title":"document_name"}')
      await open.click()
      await page.getByRole('menuitem', { name: 'DOORS’tan içe aktar' }).click()
      await page.getByRole('button', { name: 'Modül alanlarını yükle' }).click()
      await expect(validate).toBeDisabled()
      await select('Other')
      await expect(row).toContainText('0 / 4')
      await select('Doc Title')
      await expect(row).toContainText('Uçuş Test Planı')
      await expect(row).toContainText('4 / 4')
      await expect(row).not.toContainText('0 / 4')
      await page.getByRole('button', { name: 'Önerileri uygula' }).click()
      await expect(page.locator('.mapping-table tbody tr').nth(1)).toContainText('2 / 4')
      await page.screenshot({
        path: `test-results/doors-links-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await validate.click()
      await confirm.click()
      await expect(page.locator('.transfer-steps')).toHaveCount(0)
      expect(doorsRequests).toHaveLength(2)
      expect(moduleLoads).toBe(1)
      for (const body of doorsRequests)
        expect(body.mapping).toEqual({ 'Doc Title': 'document_name', Vendor: 'company' })
      expect(doorsRequests[1].confirmation_token).toBe('reviewed')
    })

    test(`stale compliance import refreshes the preview in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await routeAuthenticatedShell(page)
      await routeComplianceImportProject(page, 'editor')
      await page.route('**/api/users/preferences/', (route) =>
        json(route, { theme, has_particles: false })
      )
      let previewCount = 0
      let previewsRequested = 0
      let finishPreview!: () => void
      let finishConfirm!: () => void
      const firstPreview = new Promise<void>((resolve) => (finishPreview = resolve))
      const confirmation = new Promise<void>((resolve) => (finishConfirm = resolve))
      await page.route('**/api/projects/aesa/compliance-documents/imports/**', async (route) => {
        const url = route.request().url()
        if (url.includes('/imports/progress/')) {
          return json(route, {
            progress: {
              phase: previewCount === 0 ? 'validating' : 'saving',
              percentage: previewCount === 0 ? 53 : 75,
              processed: 400,
              total: 800
            }
          })
        }
        if (url.endsWith('/confirm/')) {
          await confirmation
          return route.fulfill({
            status: 409,
            contentType: 'application/json',
            body: JSON.stringify({
              detail: 'The reviewed records changed.',
              code: 'VERSION_CONFLICT'
            })
          })
        }
        previewsRequested++
        if (previewCount === 0) await firstPreview
        previewCount += 1
        return json(route, importPreview(`preview-${previewCount}`, previewCount))
      })
      await page.route(
        '**/api/projects/aesa/compliance-documents/imports/doors/settings/',
        (route) =>
          json(route, { module_path: '/AESA/Compliance', default_module_path: '/AESA/Default' })
      )

      await page.goto('/app/compdocs/aesa')
      const importButton = page.getByRole('button', { name: 'Import', exact: true })
      await importButton.click()
      const importMenu = page.getByRole('menu', { name: 'Import', exact: true })
      await expect(importMenu.getByRole('menuitem')).toHaveText([
        'Import Excel',
        'Import DOORS',
        'Import history'
      ])
      await importButton.press('Tab')
      await expect(importMenu).toBeHidden()
      await importButton.click()
      await importMenu.getByRole('menuitem', { name: 'Import DOORS' }).click()
      await expect(page.getByText('Import from DOORS', { exact: true })).toBeVisible()
      await expect(page.getByPlaceholder('/Project/Folder/Module')).toHaveValue('/AESA/Default')
      await page.keyboard.press('Escape')
      await expect(page.getByText('Import from DOORS', { exact: true })).toBeHidden()

      await importButton.click()
      await importMenu.getByRole('menuitem', { name: 'Import history' }).click()
      await expect(page.getByText('CompDoc import history', { exact: true })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByText('CompDoc import history', { exact: true })).toBeHidden()

      await importButton.click()
      await importMenu.getByRole('menuitem', { name: 'Import Excel' }).click()
      await expect(page.getByText('Upload Excel', { exact: true })).toBeVisible()
      await page.locator('input[type="file"]').setInputFiles({
        name: 'compliance.xlsx',
        mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        buffer: Buffer.from('mocked-workbook')
      })
      await expect(page.getByRole('button', { name: 'Upload and review' })).toHaveCount(0)
      await expect.poll(() => previewsRequested).toBe(1)
      const progress = page.getByRole('progressbar', { name: 'Import progress' })
      await expect(progress).toHaveAttribute('aria-valuenow', '53')
      await expect(page.getByText('Validating documents…', { exact: true })).toBeVisible()
      await expect(page.getByText('400 / 800 documents', { exact: true })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(progress).toBeVisible()
      finishPreview()
      await expect(page.getByText('Map Excel columns')).toBeVisible()
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
      const name = page.locator('.mapping-table tbody tr').first()
      await expect(name).toContainText('Document Name *')
      await expect(name.locator('.n-select')).toContainText('Name')
      await page.screenshot({
        path: `test-results/excel-links-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await page.getByRole('button', { name: 'Validate import' }).click()
      await expect(page.getByText('Confirm Excel Import')).toBeVisible()
      await expect(page.getByText('Source rows: 4', { exact: true })).toBeVisible()
      await expect(page.getByText('ATA: 190 → 0190 (01-90)', { exact: true })).toBeVisible()
      await expect(page.getByText('Document name: 2', { exact: true })).toBeVisible()
      await expect(page.getByText('Documents to update: 1', { exact: true })).toBeVisible()
      await expect(page.getByText('Rejected groups: 1', { exact: true })).toBeVisible()
      await expect(page.getByText('Rows 4 (line 1), 5 (line 2)', { exact: true })).toBeVisible()
      await expect(page.getByRole('cell', { name: 'DOC-24', exact: true })).toBeVisible()
      if (width === 390) {
        await page.getByText(/mapped columns$/).click()
        await expect(page.getByRole('cell', { name: 'document_name' })).toBeInViewport()
        await expect(page.getByRole('cell', { name: /Document issue: 2, 3/ })).toBeInViewport()
      }
      await expect(
        page.getByRole('cell', {
          name: 'Document issue: 2, 3 · Target date: 08.12.2026, 10.12.2026'
        })
      ).toBeVisible()
      await page.getByText('Project panel changes', { exact: true }).click()
      await expect(page.getByText('Create 29-00: Hydraulics')).toBeVisible()
      await expect(page.getByText('Update 27-00: Old name → Flight Controls')).toBeVisible()
      await page.screenshot({
        path: `test-results/compliance-import-${theme}-${width}.png`,
        fullPage: true,
        animations: 'disabled'
      })
      await page.getByRole('button', { name: 'Confirm Import' }).click()
      await expect(progress).toHaveAttribute('aria-valuenow', '75')
      await expect(page.getByText('Saving documents…', { exact: true })).toBeVisible()
      finishConfirm()

      await expect(
        page.getByText('The preview was refreshed; review it again.', { exact: false })
      ).toBeVisible()
      expect(previewCount).toBe(2)
    })
  }
}

test('Numarator groups both numbering actions and keeps unfinished allocations available while loading', async ({
  page
}) => {
  await routeAuthenticatedShell(page)
  await routeComplianceImportProject(page, 'editor')
  const collection = '**/api/projects/aesa/compliance-documents/'
  const emptyPage = { count: 0, next: null, previous: null, results: [] }
  let finishLoading!: () => void
  const loading = new Promise<void>((resolve) => (finishLoading = resolve))
  await page.route(`${collection}?*`, async (route) => {
    await loading
    return json(route, emptyPage)
  })
  await page.route(`${collection}number-allocations/?*`, (route) => json(route, emptyPage))
  await page.route(`${collection}numbering-options/`, (route) =>
    json(route, { provider: 'numarator', configured: true, available: true, formats: [] })
  )

  await page.goto('/app/compdocs/aesa')
  const trigger = page.getByRole('button', { name: 'Numarator', exact: true })
  await expect(page.getByRole('button', { name: 'Unfinished allocations' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Assign missing numbers' })).toHaveCount(0)
  await trigger.press('Enter')
  const menu = page.getByRole('menu', { name: 'Numarator', exact: true })
  const assign = menu.getByRole('menuitem', { name: 'Assign missing numbers' })
  await expect(assign).toBeDisabled()
  await menu.getByRole('menuitem', { name: 'Unfinished allocations' }).click()
  const unfinished = page.getByText('Unfinished number allocations', { exact: true })
  await expect(unfinished).toBeVisible()
  await expect(page.getByText('No unfinished allocations in this scope.')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(unfinished).toBeHidden()

  finishLoading()
  await trigger.click()
  await expect(assign).toBeEnabled()
  await assign.click()
  await expect(page.getByText('Assign cover page numbers', { exact: true })).toBeVisible()
})

for (const [theme, width] of [
  ['light', 1100],
  ['dark', 390]
] as const) {
  test(`a compliance viewer can open an import audit in ${theme} at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 850 })
    await page.emulateMedia({ colorScheme: theme })
    await routeAuthenticatedShell(page)
    await routeComplianceImportProject(page, 'viewer')
    const audit = {
      id: 'eb91bc1a-87e0-4f5a-955b-244931ad1790',
      source_filename: 'compliance.xlsx',
      imported_by_username: 'editor',
      started_at: '2026-12-09T12:00:00Z',
      duration_ms: 42,
      status: 'partial',
      total_rows: 800,
      created_count: 799,
      updated_count: 0,
      unchanged_count: 0,
      rejected_count: 1,
      mapped_columns: [{ source: 'Name', target: 'document_name' }],
      missing_columns: [],
      unmapped_columns: [],
      error_summary: [{ row: 12, code: 'IMPORT_ROW_INVALID', fields: { moc: 'Invalid MoC' } }]
    }
    const collection = '**/api/projects/aesa/compliance-documents/import-audits/'
    await page.route(`${collection}?*`, (route) =>
      json(route, { count: 1, next: null, previous: null, results: [audit] })
    )
    await page.route(`${collection}${audit.id}/`, (route) => json(route, audit))
    await page.goto('/app/compdocs/aesa')
    await page.getByRole('button', { name: 'Import', exact: true }).press('Enter')
    const actions = page.getByRole('menu', { name: 'Import', exact: true }).getByRole('menuitem')
    await expect(actions).toHaveText(['Import history'])
    await expect(page.getByRole('button', { name: 'Numarator', exact: true })).toHaveCount(0)
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(page.getByText('CompDoc import history', { exact: true })).toBeVisible()
    const details = page.getByRole('button', { name: 'Details', exact: true })
    await expect(details).toBeInViewport({ ratio: 1 })
    const scrollLeft = await details.evaluate((button) => {
      const container = button.closest<HTMLElement>('.n-scrollbar-container')!
      container.scrollLeft = container.scrollWidth
      return container.scrollLeft
    })
    expect(scrollLeft).toBeGreaterThan(0)
    await expect(details).toBeInViewport({ ratio: 1 })
    await details.click()
    await expect(page.getByText('Import audit details', { exact: true })).toBeVisible()
    await expect(page.getByText('Invalid MoC', { exact: false })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByText('Import audit details', { exact: true })).toBeHidden()
    await expect(details).toBeFocused()
  })
}

test('ECR reviewers can recheck an edited plan before approving it', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await routeAuthenticatedShell(page)
  let connected = false
  await page.route('**/api/integrations/jira/session/', (route) => {
    if (route.request().method() === 'POST') connected = true
    return json(route, {
      state: connected ? 'connected' : 'disconnected',
      expires_at: '2027-01-01T00:00:00Z'
    })
  })
  const original = ecrWorkflow()
  const workflow = {
    ...original,
    status: 'review',
    publication: { ...original.publication, job_id: null, last_error: null },
    allowed_actions: { ...original.allowed_actions, approve: true, resume: false }
  }
  const checkedProjects: string[] = []
  await page.route('**/api/workflows/ecr/**', (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/preflight/')) {
      const { project_key, extra_fields } = route.request().postDataJSON()
      checkedProjects.push(project_key)
      if (project_key === 'BWC') expect(extra_fields.customfield_34115).toEqual(['EFFECT-1'])
      return json(route, {
        ready: project_key === 'BWC',
        project_key,
        issue_type: 'ECR',
        fields: [],
        unsupported_fields: [],
        invalid_fields: [],
        warnings: [],
        effectivity_suggestion: { labels: ['All active aircraft'], values: ['EFFECT-1'] }
      })
    }
    if (path === '/api/workflows/ecr/') {
      return json(route, { count: 1, next: null, previous: null, results: [workflow] })
    }
    return json(route, { ...workflow, events: [] })
  })
  await page.goto('/app/task/ecr?ecr_workflow=ecr-workflow-1')
  const check = page.getByRole('button', { name: 'Check JIRA readiness' })
  const approve = page.getByRole('button', { name: 'Approve publication plan' })
  await expect(page.getByRole('dialog', { name: 'Connect to JIRA' })).toBeVisible()
  await expect(check).toBeDisabled()
  await page.keyboard.press('Escape')
  const review = page.getByRole('textbox', { name: 'JIRA project key' })
  await review.fill('ABC')
  await page.getByRole('button', { name: 'Connect to JIRA' }).click()
  const dialog = page.getByRole('dialog', { name: 'Connect to JIRA' })
  await dialog.locator('input').fill('fixture-session')
  await dialog.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(dialog).toBeHidden()
  await expect(review).toHaveValue('ABC')
  await review.fill('AWC')
  expect(checkedProjects).toEqual([])
  await check.click()
  await expect.poll(() => checkedProjects).toEqual(['AWC'])
  await page.getByRole('button', { name: 'Use suggestion' }).click()
  const projectKey = page.getByRole('textbox', { name: 'JIRA project key' })
  await projectKey.fill('BWC')
  await expect(approve).toBeDisabled()
  await expect(check).toBeEnabled()
  await check.click()
  await expect(approve).toBeEnabled()
  const approveBox = (await approve.boundingBox())!
  expect(approveBox.x + approveBox.width).toBeLessThanOrEqual(390)
  await page.screenshot({
    path: test.info().outputPath('ecr-readiness-dark-390.png'),
    fullPage: true
  })
  expect(checkedProjects).toEqual(['AWC', 'BWC'])
  await expect(page.getByText('BWC ECR is ready for safe publication.')).toBeVisible()
  await projectKey.fill('CWC')
  await expect(approve).toBeDisabled()
  await expect(page.getByText('BWC ECR is ready for safe publication.')).toHaveCount(0)
})

test('reconciled ECR publication resumes with a new idempotent durable attempt', async ({
  page
}) => {
  await routeAuthenticatedShell(page)
  await page.route('**/api/projects/', (route) =>
    json(route, [
      {
        slug: 'aesa',
        name: 'AESA',
        capabilities: ['jira'],
        roles: { compliance: null, organization: null, jira: 'publisher' }
      }
    ])
  )
  await page.route('**/api/integrations/jira/session/', (route) =>
    json(route, {
      state: 'connected',
      expires_at: '2026-08-18T01:00:00Z'
    })
  )

  let workflow = ecrWorkflow()
  let resumeRequested = false
  await page.route('**/api/workflows/ecr/**', async (route) => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    if (request.method() === 'POST' && pathname.endsWith('/resume/')) {
      expect(request.headers()['idempotency-key']).toBeTruthy()
      expect(request.postDataJSON()).toEqual({ version: 11 })
      resumeRequested = true
      workflow = {
        ...workflow,
        status: 'publishing',
        version: 12,
        publication: {
          ...workflow.publication,
          job_id: 'job-ecr-resume',
          job_status: 'queued'
        },
        allowed_actions: {
          approve: false,
          reject: false,
          publish: false,
          resume: false,
          cancel: true
        }
      }
      return json(route, workflow)
    }
    if (pathname.endsWith('/api/workflows/ecr/')) {
      return json(route, { count: 1, next: null, previous: null, results: [workflow] })
    }
    return json(route, { ...workflow, events: [] })
  })

  await page.goto('/app/task/ecr?ecr_workflow=ecr-workflow-1')
  await expect(page.getByText('Automatic retry is disabled.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Resume publication' }).click()
  await page.getByRole('button', { name: 'Confirm' }).click()

  await expect.poll(() => resumeRequested).toBe(true)
  await expect(page.getByText('Durable job status: queued')).toBeVisible()
})

async function routeSessionBootstrap(page: Page): Promise<void> {
  await page.route('**/api/session/', async (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      headers: { 'set-cookie': 'csrftoken=playwright-csrf; Path=/; SameSite=Lax' },
      body: JSON.stringify(anonymousSession)
    })
  })
}

async function routeAuthenticatedShell(page: Page): Promise<void> {
  await page.route('**/api/session/', (route) => json(route, authenticatedSession))
  await page.route('**/api/users/preferences/', (route) => json(route, {}))
  await page.route('**/api/releases/**', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/projects/', (route) => json(route, []))
}

for (const theme of ['light', 'dark'] as const) {
  for (const width of [320, 390, 1440]) {
    test(`compliance toolbar in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await routeAuthenticatedShell(page)
      await routeComplianceImportProject(page, 'viewer')
      await page.route('**/api/users/preferences/', (route) =>
        json(route, { theme, has_particles: false })
      )
      await page.goto('/app/compdocs/aesa?archived=true')
      const search = page.getByRole('textbox', { name: 'Search documents' })
      await expect(search).toBeVisible()
      await expect(page.getByLabel('Page Size', { exact: true })).toBeVisible()
      await expect(page.getByText('Archived', { exact: true })).toHaveCount(0)
      await expect(page.getByLabel('Quick filter', { exact: true })).toHaveCount(0)
      await search.focus()
      await search.press('Tab')
      await expect(search).not.toBeFocused()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width
      )
      await expect(page.getByRole('button', { name: 'Summary', exact: true })).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Numarator', exact: true })).toHaveCount(0)
    })
  }
}

for (const [width, theme] of [
  [1440, 'light'],
  [390, 'dark']
] as const) {
  test(`manager confirms permanent document deletion at ${width}px in ${theme}`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await routeAuthenticatedShell(page)
    await routeComplianceImportProject(page, 'manager')
    await page.route('**/api/users/preferences/', (route) =>
      json(route, { theme, has_particles: false })
    )
    const base = '**/api/projects/aesa/compliance-documents/'
    const row = {
      id: 'sample',
      project_slug: 'aesa',
      document_name: 'Flight report',
      document_no: 'TD-42',
      version: 3
    }
    const requests: unknown[] = []
    await page.route(`${base}numbering-options/`, (route) =>
      json(route, { configured: false, available: false, formats: [] })
    )
    await page.route(`${base}?*`, (route) => {
      const results = requests.length ? [] : [row]
      return json(route, { count: results.length, next: null, previous: null, results })
    })
    await page.route(`${base}sample/`, (route) => {
      if (route.request().method() === 'GET') return json(route, row)
      expect(route.request().method()).toBe('DELETE')
      requests.push(route.request().postDataJSON())
      return route.fulfill({ status: 204 })
    })
    await page.goto('/app/compdocs/aesa')
    const link = page.getByRole('link', { name: 'Flight report' })
    await link.click()
    const drawer = page.locator('.n-drawer')
    const action = drawer.getByRole('button', { name: 'Delete', exact: true })
    await action.press('Enter')
    const dialog = page.getByRole('dialog').filter({ hasText: 'Delete document?' })
    await expect(dialog).toContainText('Flight report (TD-42)')
    await expect(dialog).toContainText('This action cannot be undone.')
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await expect(dialog).toBeHidden()
    expect(requests).toHaveLength(0)
    await action.click()
    await dialog.getByRole('button', { name: 'Delete', exact: true }).click()
    await expect(drawer).toBeHidden()
    await expect(link).toHaveCount(0)
    await expect(page).toHaveURL(/\/compdocs\/aesa$/)
    expect(requests).toEqual([{ version: 3, confirm_document_id: 'sample' }])
  })
}

test('leaving an unsaved compliance draft requires confirmation', async ({ page }) => {
  await routeAuthenticatedShell(page)
  await routeComplianceImportProject(page, 'editor')
  await page.route('**/api/projects/aesa/compliance-documents/numbering-options/', (route) =>
    json(route, { configured: false, available: false, formats: [] })
  )
  await page.route('**/api/projects/aesa/compliance-documents/dashboard/', (route) =>
    json(route, dashboardSummary('aesa'))
  )
  await page.route('**/api/projects/aesa/compliance-documents/dashboard/risks/**', (route) =>
    json(route, dashboardRiskPage(dashboardSummary('aesa').risk.priorities))
  )
  await page.goto('/app/compdocs/aesa')
  await page.getByRole('link', { name: 'Project Dashboard' }).click()
  await expect(page).toHaveURL(/aesa\/dashboard$/)
  await page.goBack()
  await page.getByRole('button', { name: 'New document', exact: true }).click()
  const name = page.getByRole('textbox', { name: 'Document Name', exact: true })
  await name.fill('Draft for AESA')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Keep editing' }).click()
  await expect(name).toHaveValue('Draft for AESA')
  await expect(page.getByRole('button', { name: 'Keep editing' })).toBeHidden()
  await page.goForward()
  await page.getByRole('button', { name: 'Discard', exact: true }).click()
  await expect(name).toBeHidden()
  await expect(page).toHaveURL(/aesa\/dashboard$/)
})

async function routeComplianceImportProject(
  page: Page,
  role: 'editor' | 'viewer' | 'manager'
): Promise<void> {
  await page.route('**/api/projects/', (route) =>
    json(route, [
      {
        slug: 'aesa',
        name: 'AESA',
        capabilities: ['certification', 'office', 'doors'],
        roles: { compliance: role, organization: null, jira: null }
      }
    ])
  )
  const documents = '**/api/projects/aesa/compliance-documents/'
  await page.route(`${documents}fields/`, (route) =>
    json(route, {
      schema_version: 5,
      project: 'aesa',
      fields: [{ key: 'document_name', label: 'Document Name', required: true, read_only: false }]
    })
  )
  const emptyPage = { count: 0, next: null, previous: null, results: [] }
  for (const suffix of ['?*', 'options/**', 'import-audits/?*']) {
    await page.route(`${documents}${suffix}`, (route) => json(route, emptyPage))
  }
}

function completedJob() {
  return {
    id: 'job-presentation',
    kind: 'presentations.convert',
    title: 'Convert presentation',
    status: 'succeeded',
    progress: 100,
    message: 'Presentation converted.',
    error_code: '',
    input_name: 'reviewed.pptx',
    output_name: 'reviewed.zip',
    result_summary: { presentation_id: 'presentation-1' },
    attempt: 1,
    max_attempts: 1,
    source_job: null,
    request_id: 'request-presentation',
    created_at: '2026-08-18T00:00:00Z',
    started_at: '2026-08-18T00:00:01Z',
    completed_at: '2026-08-18T00:00:02Z',
    confirmation_expires_at: null,
    updated_at: '2026-08-18T00:00:02Z',
    can_cancel: false,
    download_url: '/api/jobs/job-presentation/download/',
    recovery_hint: '',
    jira_draft: null
  }
}

function completedLinkerJob() {
  return {
    ...completedJob(),
    id: 'job-poc-linker',
    kind: 'doors.link_requirements',
    title: 'Preview requirement links',
    message: 'Requirement link preview completed.',
    input_name: 'requirement-link-input.json',
    output_name: 'requirement-link-result.json',
    result_summary: {},
    request_id: 'request-poc-linker',
    download_url: '/api/jobs/job-poc-linker/download/'
  }
}

function importPreview(confirmationToken: string, updatedCount: number) {
  return {
    source_columns: ['Name', 'Legacy title'],
    target_fields: [
      { key: 'company', label: 'Company', required: false },
      { key: 'document_name', label: 'Document Name', required: true }
    ],
    total_rows: 4,
    header_row: 1,
    mapped_columns: [{ source: 'Name', target: 'document_name' }],
    unmapped_columns: [],
    missing_columns: [],
    invalid_documents: [
      {
        row: 4,
        source_rows: [4, 5],
        positions: [
          { row: 4, line: 1 },
          { row: 5, line: 2 }
        ],
        code: 'IMPORT_FIELD_CONFLICT',
        document_no: 'DOC-24',
        fields: { document_issue: ['2', '3'], target_date: ['2026-12-08', '2026-12-10'] }
      }
    ],
    created_count: 0,
    warnings: [
      { row: 2, code: 'IMPORT_ATA_LEADING_ZERO', fields: { ata: ['190 → 0190 (01-90)'] } },
      { row: 2, code: 'IMPORT_EMPTY_LINES_REMOVED', fields: { document_name: [2] } }
    ],
    warning_count: 2,
    updated_count: updatedCount,
    unchanged_count: 0,
    rejected_count: 1,
    panel_changes: [
      { ata: '29-00', old_name: null, new_name: 'Hydraulics', action: 'create' },
      { ata: '27-00', old_name: 'Old name', new_name: 'Flight Controls', action: 'update' }
    ],
    confirmation_token: confirmationToken,
    database_state_protected: true
  }
}

function ecrWorkflow() {
  return {
    id: 'ecr-workflow-1',
    status: 'reconciliation_required',
    version: 11,
    project_slugs: ['aesa'],
    snapshot: {
      ecr_number: 'ECR-2026-001',
      title: 'Reviewed propulsion change',
      project: 'AESA',
      change_class: 'Class I',
      change_type: 'Design',
      effectivity: 'All',
      track_type: 'CRB',
      record_of_change: 'Controlled change',
      requestor: 'Engineering',
      originator: 'Systems',
      ata: '71',
      subata: '',
      initiator: 'Test Operator',
      justification: 'Verified requirement',
      proposed_solution: 'Reviewed implementation',
      nonimplementation_consequence: 'Schedule impact',
      impacted_groups: 'Engineering'
    },
    approval: {
      project_key: 'AWC',
      extra_fields: {},
      subtasks: [],
      approved_at: '2026-08-18T00:00:00Z',
      rejected_at: null
    },
    publication: {
      job_id: 'job-ecr-previous',
      job_status: 'reconciliation_required',
      jira_issue_key: '',
      attachment_confirmed: false,
      subtasks_confirmed: 0,
      subtasks_total: 0,
      published_at: null,
      last_error: {
        code: 'ECR_RECONCILIATION_REQUIRED',
        detail: 'The previous external result is uncertain.'
      }
    },
    allowed_actions: {
      approve: false,
      reject: false,
      publish: false,
      resume: true,
      cancel: false
    },
    created_at: '2026-08-18T00:00:00Z',
    updated_at: '2026-08-18T00:05:00Z'
  }
}

async function json(
  route: Route,
  body: unknown,
  headers: Record<string, string> = {}
): Promise<void> {
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    headers,
    body: JSON.stringify(body)
  })
}

test('Numarator validates in the allocation dialog and refreshes options only after verification', async ({
  page
}) => {
  await routeAuthenticatedShell(page)
  await routeComplianceImportProject(page, 'editor')
  let state = 'disconnected'
  const optionReads: string[] = []
  let allocations = 0
  const collection = '**/api/projects/aesa/compliance-documents/'
  await page.route(collection + '?*', (route) =>
    json(route, { count: 0, results: [], next: null, previous: null })
  )
  await page.route(collection + 'numbering-options/', (route) => {
    optionReads.push(state)
    return json(route, {
      provider: 'numarator',
      configured: true,
      available: state === 'connected',
      formats: []
    })
  })
  await page.route(collection + 'number-allocations/**', (route) => {
    if (route.request().method() === 'POST') allocations++
    return json(route, {})
  })
  await page.route('**/api/integrations/numarator/connection/', (route) => {
    if (route.request().method() === 'POST') state = 'checking'
    else if (state === 'checking') state = 'connected'
    return json(route, {
      state,
      version: state === 'disconnected' ? 0 : 1,
      configured: true,
      can_connect: true
    })
  })
  await page.goto('/app/compdocs/aesa')
  await page.getByRole('button', { name: 'Numarator', exact: true }).click()
  expect(optionReads).toEqual(['disconnected'])
  await page.getByRole('menuitem', { name: 'Assign missing numbers' }).click()
  const modal = page.getByRole('dialog', { name: 'Connect to Numarator' })
  await modal.locator('input').fill('fixture-only')
  await modal.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(modal).toContainText('Validating credentials.')
  expect(optionReads).toEqual(['disconnected', 'disconnected'])
  await expect(modal).toBeHidden()
  await expect.poll(() => optionReads).toEqual(['disconnected', 'disconnected', 'connected'])
  await expect(page.getByText('Assign cover page numbers', { exact: true })).toBeVisible()
  expect(allocations).toBe(0)
})

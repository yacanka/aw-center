import { expect, test, type BrowserContext, type Page } from '@playwright/test'

const changesPath = '/api/attention/jobs/changes/'
const empty = { count: 0, results: [], next: null, previous: null }
const timestamp = '2026-12-10T08:40:00Z'
const profiles = {
  71: { language: 'tr', theme: 'dark', name: 'E00071' },
  72: { language: 'en', theme: 'light', name: 'E00072' }
} as const
type Account = keyof typeof profiles

function job(owner: Account, id: number, failed: boolean) {
  return {
    id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
    title: `Synthetic conversion ${owner}-${id}`,
    kind: 'media.convert',
    status: failed ? 'failed' : 'running',
    progress: 80,
    message: failed ? 'The job exceeded its time limit.' : 'Converting',
    error_code: failed ? 'JOB_TIMEOUT' : '',
    recovery_hint: failed ? 'Review the result before submitting another job.' : '',
    attempt: 1,
    max_attempts: 2,
    can_cancel: false,
    result_summary: {},
    events: [],
    created_at: timestamp,
    updated_at: timestamp,
    completed_at: failed ? timestamp : null,
    download_url: null
  }
}

async function mockWorkspace(context: BrowserContext, initial: Account) {
  let account: Account | undefined = initial
  const events = new Map<Account, number[]>()
  const requests: { page: Page; owner: Account; after: number }[] = []
  const writes: string[] = []
  const details: string[] = []
  const filters: string[] = []
  await context.route('**/api/**', async (route) => {
    const request = route.request()
    const { pathname, searchParams } = new URL(request.url())
    const method = request.method()
    if (pathname === '/api/session/') {
      if (method === 'DELETE') {
        account = undefined
        return route.fulfill({ status: 204 })
      }
      if (method === 'POST') account = 72
      return route.fulfill({
        json: account
          ? {
              state: 'authenticated',
              user: {
                id: account,
                username: profiles[account].name,
                is_active: true,
                is_superuser: false,
                is_staff: false,
                permissions: [],
                group_details: []
              }
            }
          : { state: 'anonymous', user: null }
      })
    }
    if (!account)
      return route.fulfill({ status: 401, json: { code: 'NOT_AUTHENTICATED', detail: 'Sign in.' } })
    if (method !== 'GET') {
      writes.push(method + ' ' + pathname)
      return route.fulfill({ status: 405, json: {} })
    }
    const owner = account
    const ids = events.get(owner) ?? []
    if (pathname === changesPath) {
      const after = Number(searchParams.get('after') ?? 80)
      requests.push({ page: request.frame().page(), owner, after })
      return route.fulfill({
        json: {
          account: owner,
          baseline: 80,
          cursor: Math.max(80, ...ids),
          more: false,
          items: ids
            .filter((id) => id > after)
            .map((id) => ({
              job_id: job(owner, id, true).id,
              event_id: id,
              status: 'failed',
              code: 'JOB_TIMEOUT'
            }))
        }
      })
    }
    if (pathname === '/api/users/preferences/') {
      const { theme, language } = profiles[owner]
      return route.fulfill({ json: { theme, language, has_particles: false } })
    }
    if (pathname === '/api/projects/') return route.fulfill({ json: [] })
    if (pathname.startsWith('/api/releases/release-notes/unseen'))
      return route.fulfill({ status: 204 })
    if (
      pathname.startsWith('/api/releases/release-notes/history') ||
      pathname === '/api/compliance/follows/'
    )
      return route.fulfill({ json: empty })
    if (pathname === '/api/integrations/') return route.fulfill({ json: { integrations: [] } })
    if (pathname === '/api/attention/')
      return route.fulfill({
        json: {
          generated_at: timestamp,
          summary: { total: 0, critical: 0, warning: 0 },
          items: []
        }
      })
    if (pathname === '/api/jobs/system/')
      return route.fulfill({
        json: {
          available: true,
          active_workers: 1,
          counts: { running: ids.length ? 0 : 1 }
        }
      })
    if (pathname === '/api/jobs/') {
      if (searchParams.get('attention') === 'true') filters.push('attention')
      if (searchParams.get('status') === 'succeeded') return route.fulfill({ json: empty })
      const results = ids.length ? ids.map((id) => job(owner, id, true)) : [job(owner, 101, false)]
      return route.fulfill({ json: { ...empty, count: results.length, results } })
    }
    for (const id of ids) {
      const detail = job(owner, id, true)
      if (pathname === '/api/jobs/' + detail.id + '/') {
        details.push(detail.title)
        return route.fulfill({ json: detail })
      }
    }
    return route.fulfill({ status: 404, json: {} })
  })
  return {
    requests,
    writes,
    details,
    filters,
    fail: (owner: Account, ...ids: number[]) => events.set(owner, ids)
  }
}

async function reconnect(page: Page) {
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === changesPath)
  await page.bringToFront()
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await (await response).finished()
}

test('keeps the dark desktop empty state fixed during automatic refresh', async ({
  context,
  page
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await mockWorkspace(context, 71)
  let releasePoll!: () => void
  const delayedResponse = new Promise<void>((resolve) => (releasePoll = resolve))
  let reads = 0
  await page.route(
    ({ pathname, searchParams }) => pathname === '/api/jobs/' && searchParams.has('attention'),
    async (route) => {
      if (++reads > 1) await delayedResponse
      await route.fulfill({ json: empty })
    }
  )
  try {
    await page.goto('/app/jobs?status=attention')
    const message = page.getByRole('heading', { name: 'Müdahale bekleyen iş yok' })
    const refresh = page.getByRole('button', { name: 'Yenile', exact: true })
    const fill = refresh.locator('.jobs-refresh-fill')
    await expect(message).toBeVisible()
    const originalPosition = await message.boundingBox()
    await expect(fill).toHaveCSS('animation-duration', '3s')
    await expect.poll(async () => (await fill.boundingBox())?.width ?? 0).toBeGreaterThan(10)
    await expect.poll(() => reads).toBe(2)
    await expect(message).toBeVisible()
    expect(await message.boundingBox()).toEqual(originalPosition)
    await expect(refresh).toBeEnabled()
    await expect(fill).toHaveCSS('animation-name', 'none')

    const options = page.getByRole('button', { name: 'Yenileme seçenekleri' })
    await expect(options).toHaveText('')
    await expect(refresh).toHaveAccessibleDescription('Otomatik yenileme açık')
    await expect(options).toHaveAttribute('aria-expanded', 'false')
    const appFont = await page.locator('html').evaluate((root) => getComputedStyle(root).fontFamily)
    expect(appFont).toMatch(/^v-sans,/)
    await expect(page.getByRole('heading', { name: 'İşlerim', exact: true })).toHaveCSS(
      'font-family',
      appFont
    )
    await expect(options).toHaveCSS('font-family', appFont)
    await options.press('Enter')
    await expect(page.getByText('Otomatiği duraklat', { exact: true })).toBeVisible()
    await options.press('ArrowDown')
    await options.press('Enter')
    await expect(refresh).toHaveAccessibleDescription('Otomatik yenileme duraklatıldı')
    await expect(fill).toHaveCount(0)
    await expect(options).toHaveAttribute('aria-expanded', 'false')
    releasePoll()
    await expect(page.getByRole('button', { name: 'Tüm işleri göster' })).toBeVisible()
    await page.getByRole('button', { name: 'Filtreler', exact: true }).click()
    const clearFilters = page.getByRole('button', { name: 'Filtreleri temizle' })
    await expect(clearFilters).toHaveText('')
    const controlTops = await page
      .locator('.jobs-filter-fields > *')
      .evaluateAll((controls) => controls.map((control) => control.getBoundingClientRect().top))
    expect(controlTops).toHaveLength(6)
    expect(Math.max(...controlTops) - Math.min(...controlTops)).toBeLessThanOrEqual(1)
    await clearFilters.click()
    await expect(page).toHaveURL('/app/jobs')
    await expect(page.getByRole('heading', { name: job(71, 101, false).title })).toBeVisible()
  } finally {
    releasePoll()
  }
})

test('fits the job list, download and details in a narrow light window', async ({
  context,
  page
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockWorkspace(context, 72)
  const finished = {
    ...job(72, 201, false),
    title: 'Split PDF',
    status: 'succeeded',
    progress: 100,
    output_name: 'document-export.zip',
    download_url: '/api/jobs/test-output/',
    completed_at: timestamp
  }
  await page.route(
    ({ pathname }) => pathname === '/api/jobs/',
    (route) =>
      route.fulfill({ json: { ...empty, count: 2, results: [finished, job(72, 101, false)] } })
  )
  await page.route('**/api/jobs/test-output/', (route) =>
    route.fulfill({ body: 'fixture output', contentType: 'application/zip' })
  )
  await page.route('**/api/jobs/' + finished.id + '/', (route) => route.fulfill({ json: finished }))
  await page.goto('/app/jobs')
  const fill = page
    .getByRole('button', { name: 'Refresh', exact: true })
    .locator('.jobs-refresh-fill')
  await expect(fill).toBeVisible()
  await expect(fill).toHaveCSS('animation-name', 'none')
  const row = page
    .getByRole('article')
    .filter({ has: page.getByRole('heading', { name: 'Split PDF' }) })
  const download = row.getByRole('button', { name: 'Download' })
  await expect(row.getByText('document-export.zip')).toBeVisible()
  await expect(download).toBeInViewport({ ratio: 1 })
  await expect(page.getByRole('heading', { name: 'Synthetic conversion 72-101' })).toBeVisible()
  const geometry = await page.locator('.jobs-list').evaluate((list) => ({
    scrollWidth: list.scrollWidth,
    clientWidth: list.clientWidth
  }))
  expect(geometry.scrollWidth).toBeLessThanOrEqual(geometry.clientWidth)
  const filters = page.getByRole('button', { name: 'Filters', exact: true })
  await filters.click()
  const clearFilters = page.getByRole('button', { name: 'Clear filters' })
  await expect(clearFilters).toBeInViewport({ ratio: 1 })
  const filterTops = await page
    .locator('.jobs-filter-fields > *')
    .evaluateAll((controls) => controls.map((control) => control.getBoundingClientRect().top))
  expect(filterTops[5]).toBeCloseTo(filterTops[4]!, 0)
  await filters.click()
  const file = page.waitForEvent('download')
  await download.click()
  expect((await file).suggestedFilename()).toBe('document-export.zip')
  await row.getByRole('button', { name: 'Details' }).click()
  await expect(page.locator('.n-drawer-content')).toContainText('Created')
})

for (const owner of [71, 72] as const) {
  const turkish = owner === 71
  const action = turkish ? 'İşi aç' : 'Open job'
  const heading = turkish ? 'Bir iş müdahale bekliyor' : 'A job needs attention'
  test(`only one tab notifies after changing pages and opens the right job in ${profiles[owner].language}`, async ({
    context,
    page
  }) => {
    const workspace = await mockWorkspace(context, owner)
    const current = job(owner, 101, true)
    await page.goto('/app/jobs')
    await expect(page.getByText(current.title, { exact: true })).toBeVisible()
    await expect
      .poll(() => workspace.requests.filter((r) => r.page === page).length)
      .toBeGreaterThan(0)
    await page.getByRole('button', { name: /Account and settings/ }).click()
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
    const other = await context.newPage()
    await other.goto('/app/home')
    await expect(
      other.getByRole('button', {
        name: turkish ? 'Müdahale bekleyen işler' : 'Jobs needing attention'
      })
    ).toBeVisible()
    await expect
      .poll(() => workspace.requests.filter((r) => r.page === other).length)
      .toBeGreaterThan(0)
    await page.bringToFront()
    const focused = page.getByRole('button', { name: 'Sign out' })
    await focused.focus()
    workspace.fail(owner, 101)
    await reconnect(page)
    const notice = page.locator('.n-notification').filter({ hasText: heading })
    await expect(notice).toHaveCount(1)
    await expect(focused).toBeFocused()
    await expect(notice).not.toContainText(/Synthetic conversion|JOB_TIMEOUT/)
    await reconnect(other)
    // The other real tab reads the overlapping event again, using the shared cursor.
    expect(workspace.requests.filter((r) => r.page === other).at(-1)?.after).toBe(85)
    await expect(other.getByText(heading, { exact: true })).toHaveCount(0)
    await page.bringToFront()
    await notice.getByRole('button', { name: action, exact: true }).click()
    await expect(page).toHaveURL('/app/jobs?job=' + current.id)
    const drawer = page.locator('.n-drawer-content')
    await expect(drawer).toContainText(current.title)
    await expect(drawer).toContainText(turkish ? 'Yanıt zamanında alınamadı.' : current.message)
    expect(workspace.details).toEqual([current.title])
    expect(workspace.writes).toEqual([])
  })
}

test('a failure in view stays inline and is not announced when leaving the page', async ({
  page,
  context
}) => {
  const workspace = await mockWorkspace(context, 72)
  await page.goto('/app/jobs')
  const current = job(72, 101, true)
  await expect(page.getByText(current.title, { exact: true })).toBeVisible()
  await expect.poll(() => workspace.requests.length).toBeGreaterThan(0)
  workspace.fail(72, 101)
  await page.getByRole('button', { name: 'Refresh', exact: true }).click()
  const message = page.getByText(current.message, { exact: false })
  await message.scrollIntoViewIfNeeded()
  await expect(message).toBeInViewport()
  await reconnect(page)
  const notice = page.getByRole('button', { name: 'Open job', exact: true })
  await expect(notice).toHaveCount(0)
  await page.getByRole('button', { name: /Account and settings/ }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  await reconnect(page)
  expect(workspace.requests.at(-1)?.after).toBe(85)
  await expect(notice).toHaveCount(0)
  expect(workspace.writes).toEqual([])
})

test('logout clears notices and a different account opens its own combined failure list', async ({
  context,
  page
}) => {
  const workspace = await mockWorkspace(context, 71)
  await page.goto('/app/settings')
  const signOut = page.getByRole('button', { name: 'Sign out' })
  await expect(signOut).toBeVisible()
  await expect.poll(() => workspace.requests.length).toBeGreaterThan(0)
  workspace.fail(71, 101)
  await reconnect(page)
  const old = page.getByRole('button', { name: 'İşi aç', exact: true })
  await expect(old).toBeVisible()
  await signOut.click()
  await expect(page).toHaveURL(/\/app\/login/)
  await expect(old).toHaveCount(0)
  await page.getByPlaceholder('Enter your registration number').fill(profiles[72].name)
  await page.getByPlaceholder('Enter your password').fill('fixture-login')
  await page.getByRole('button', { name: 'Login', exact: true }).click()
  await expect(
    page.getByRole('button', { name: 'Account and settings: ' + profiles[72].name })
  ).toBeVisible()
  await expect.poll(() => workspace.requests.some((r) => r.owner === 72)).toBe(true)
  workspace.fail(72, 101, 102)
  await reconnect(page)
  const review = page.getByRole('button', { name: 'Review jobs', exact: true })
  await expect(review).toHaveCount(1)
  await review.click()
  await expect(page).toHaveURL('/app/jobs?status=attention')
  await expect(page.getByText(job(72, 101, true).title, { exact: true })).toBeVisible()
  await expect(page.getByText(job(72, 102, true).title, { exact: true })).toBeVisible()
  await expect(page.getByText(job(71, 101, true).title, { exact: true })).toHaveCount(0)
  expect(workspace.filters).toContain('attention')
  expect(workspace.details).toEqual([])
  expect(workspace.writes).toEqual([])
})

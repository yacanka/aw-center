import { expect, test, type Page } from '@playwright/test'
import type { IssueProvider } from '../../src/features/integrations/api/issueLookup'

async function openRegister(
  page: Page,
  theme: 'light' | 'dark',
  integrate = true,
  providers: IssueProvider[] = ['docproof', 'teamcenter'],
  office = true
) {
  const calls: { dp: string[]; tc: string[] } = { dp: [], tc: [] }
  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const { pathname: path, searchParams } = new URL(request.url())
    let body: unknown = { count: 0, results: [], next: null, previous: null }
    if (path === '/api/session/')
      body = {
        state: 'authenticated',
        user: {
          id: 1,
          username: 'reviewer',
          is_active: true,
          preferences: { theme, language: 'tr', has_particles: false }
        }
      }
    else if (path === '/api/users/preferences/')
      body = { theme, language: 'tr', has_particles: false }
    else if (path === '/api/projects/')
      body = [
        {
          slug: 'atlas',
          name: 'Atlas',
          capabilities: ['certification', ...providers, ...(office ? ['office'] : [])],
          roles: { compliance: 'viewer', jira: null, organization: null },
          issue_check_providers: providers,
          compliance_permissions: integrate ? ['read', 'integrate'] : ['read']
        }
      ]
    else if (path.endsWith('/fields/'))
      body = {
        schema_version: 5,
        project: 'atlas',
        fields: [
          ['document_name', 'Belge adı'],
          ['company', 'Company'],
          ['document_no', 'Belge no'],
          ['document_issue', 'Issue'],
          ['cover_page', 'Kapak']
        ].map(([key, label]) => ({ key, label, required: false, read_only: false }))
      }
    else if (path.endsWith('/statuses/')) body = []
    else if (path.endsWith('/compliance-documents/'))
      body = {
        count: 1,
        next: null,
        previous: null,
        results: [
          {
            id: '00000000-0000-4000-8000-000000000123',
            version: 1,
            document_name: 'Uçuş Kumanda Sistemi',
            company: 'Atlas Systems',
            document_no: 'ATL-027-04',
            document_issue: '3',
            cover_page: { number: 'CP-27', issue: '2', version: 1 },
            status: 'airworthiness_review'
          }
        ]
      }
    else if (path.endsWith('/docproof/search/')) {
      expect(searchParams.get('project_slug')).toBe('atlas')
      calls.dp.push(searchParams.get('document_no')!)
      body = 4
    } else if (path.endsWith('/teamcenter/document-issue/')) {
      const { document_number, start, project_slug } = request.postDataJSON()
      expect(project_slug).toBe('atlas')
      calls.tc.push(document_number)
      const revision = (issue: string, status: string) => ({
        document_number,
        issue,
        name: 'Example',
        released_at: issue === '3' ? '2026-12-31T22:15:00+01:00' : null,
        statuses: [status]
      })
      body =
        start === 0
          ? { results: [revision('1', 'Released'), revision('4', 'In Work')], next_start: 5 }
          : { results: [revision('3', 'Released'), revision('5', 'In Work')], next_start: null }
    } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    return route.fulfill({ json: body })
  })
  await page.goto('/app/compdocs/atlas')
  return calls
}

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`compare registered, DocProof and Teamcenter issues in place (${theme} ${width})`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      const calls = await openRegister(page, theme)
      const issue = page.locator('.issue-trigger').first()
      await expect(issue).toHaveText('3')
      const rowHeight = await issue.evaluate((node) => node.closest('tr')!.clientHeight)
      await issue.click()
      const dialog = page.getByRole('dialog', { name: 'Revizyon kontrolü' })
      await expect(dialog).toBeVisible()
      expect(calls).toEqual({ dp: [], tc: [] })
      await dialog.getByRole('button', { name: 'Revizyonları kontrol et · DocProof' }).click()
      await expect(issue).toContainText('≠ DP 4')
      expect(calls.tc).toEqual([])
      await dialog.getByRole('button', { name: 'Revizyonları kontrol et · Teamcenter' }).click()
      await expect(issue).toContainText('✓ TC 3')
      const readable = await issue
        .locator('.n-tag__content')
        .evaluateAll((tags) => tags.every((tag) => tag.scrollWidth <= tag.clientWidth))
      expect(readable).toBe(true)
      expect(await issue.evaluate((node) => node.closest('tr')!.clientHeight)).toBe(rowHeight)
      await expect(dialog.getByText('In Work')).toHaveCount(2)
      await expect(dialog).toContainText('ATL-027-04')
      await expect(dialog).toContainText('Yayın tarihi 01.01.2027 00:15')
      await expect(page.locator('.n-drawer-content')).toHaveCount(0)
      await expect(dialog).toBeInViewport({ ratio: 0.98 })
      await page.screenshot({
        path: `test-results/issue-popover-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await dialog.getByRole('button', { name: 'Yenile · Teamcenter' }).click()
      await expect.poll(() => calls.tc.length).toBe(4)
      await dialog.getByRole('button', { name: 'Kapat' }).click()
      await expect(dialog).toBeHidden()
      await issue.click()
      await expect(dialog).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(dialog).toBeHidden()
      const cover = page.locator('.issue-trigger').last()
      await cover.press('Enter')
      await expect(dialog).toContainText('CP-27')
      await dialog.getByRole('button', { name: 'Revizyonları kontrol et · Teamcenter' }).click()
      await expect(dialog).toContainText('Yayın tarihi 01.01.2027 00:15')
      await expect(dialog).toBeInViewport({ ratio: 0.98 })
      await expect(cover).toContainText('≠ TC 3')
      expect(calls.dp).toEqual(['ATL-027-04'])
      expect(calls.tc.slice(-2)).toEqual(['CP-27', 'CP-27'])
      expect(errors).toEqual([])
    })
  }
}

for (const [code, message] of [
  ['DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE', 'EDMS’te yayımlandı, son revizyon doğrulanamadı'],
  ['DOCPROOF_INCOMPLETE_RESULTS', 'Sonuçlar eksik'],
  ['AMBIGUOUS_COMPANY', 'Belge numarası birden fazla şirkete ait']
]) {
  test(`shows ${code} without an unverified revision`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 900 })
    await openRegister(page, 'dark')
    let lookups = 0
    await page.route('**/docproof/search/**', (route) => {
      lookups++
      return route.fulfill({
        status: code === 'AMBIGUOUS_COMPANY' ? 409 : 502,
        json: { code, detail: 'Verification unavailable' }
      })
    })
    const issue = page.locator('.issue-trigger').first()
    await issue.click()
    const dialog = page.getByRole('dialog', { name: 'Revizyon kontrolü' })
    await dialog.getByRole('button', { name: 'Revizyonları kontrol et · DocProof' }).click()
    await expect(dialog).toContainText(message)
    await expect(dialog).not.toContainText('Yayımlanmadı')
    await expect(issue).not.toContainText('≠')
    expect(lookups).toBe(1)
    expect(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true)
  })
}

test('bulk menu checks only the selected provider', async ({ page }) => {
  const calls = await openRegister(page, 'light')
  await page.getByRole('button', { name: 'Revizyonları kontrol et' }).click()
  const menu = page.getByRole('menu', { name: 'Revizyonları kontrol et' })
  await expect(menu.getByRole('menuitem')).toHaveText(['DocProof', 'Teamcenter'])
  await menu.getByRole('menuitem', { name: 'Teamcenter' }).click()
  await expect(page.getByText('Kontrol edilen 2/2')).toBeVisible()
  expect(calls.dp).toEqual([])
  expect(calls.tc.sort()).toEqual(['ATL-027-04', 'ATL-027-04', 'CP-27', 'CP-27'])
})

for (const provider of ['docproof', 'teamcenter'] as const) {
  test(`checks the sole configured provider directly in the table and toolbar (${provider})`, async ({
    page
  }) => {
    const calls = await openRegister(page, 'light', true, [provider])
    const active = provider === 'docproof' ? calls.dp : calls.tc
    const inactive = provider === 'docproof' ? calls.tc : calls.dp
    await page.locator('.issue-trigger').first().click()
    const dialog = page.getByRole('dialog', { name: 'Revizyon kontrolü' })
    await expect(dialog).toContainText(provider === 'docproof' ? 'DocProof' : 'Teamcenter')
    await expect(dialog).not.toContainText(provider === 'docproof' ? 'Teamcenter' : 'DocProof')
    await expect.poll(() => active.length).toBe(provider === 'docproof' ? 1 : 2)
    await dialog.getByRole('button', { name: 'Kapat' }).click()
    await page.getByRole('button', { name: 'Revizyonları kontrol et', exact: true }).click()
    await expect(page.getByText('Kontrol edilen 2/2')).toBeVisible()
    await expect(page.getByRole('menu', { name: 'Revizyonları kontrol et' })).toHaveCount(0)
    expect(active).toContain('CP-27')
    expect(inactive).toEqual([])
  })
}

test('register searches on pause, clears immediately and exports the full register to Excel', async ({
  page
}) => {
  const queries: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname.endsWith('/compliance-documents/'))
      queries.push(url.searchParams.get('search') || '')
  })
  await openRegister(page, 'light')
  const search = page.getByRole('textbox', { name: 'Belgelerde ara' })
  await expect(page.getByText('Atlas Systems', { exact: true })).toBeVisible()
  await expect(page.locator('.issue-trigger').first()).toBeVisible()
  await expect(page.locator('.n-pagination .n-select')).toHaveCount(0)
  queries.length = 0
  await search.fill('AT')
  await search.fill('ATL')
  await expect.poll(() => queries).toEqual(['ATL'])
  await search.fill('')
  await expect.poll(() => queries).toEqual(['ATL', ''])
  await page.route('**/compliance-documents/export/', (route) =>
    route.fulfill({
      body: 'workbook',
      contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    })
  )
  await page.getByRole('button', { name: 'Dışa aktar', exact: true }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('menuitem', { name: 'Excel’e aktar' }).click()
  expect((await download).suggestedFilename()).toBe('ATLAS Compliance Documents.xlsx')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('connecting a missing revision source keeps the comparison and queries only that source', async ({
  page
}) => {
  const calls = await openRegister(page, 'light')
  let connected = false
  await page.route('**/api/integrations/docproof/search/**', (route) =>
    connected
      ? route.fallback()
      : route.fulfill({
          status: 409,
          json: { code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect DocProof.' }
        })
  )
  await page.route('**/api/integrations/docproof/connection/', (route) => {
    if (route.request().method() === 'POST') connected = true
    return route.fulfill({
      json: {
        can_connect: true,
        configured: true,
        state: connected ? 'connected' : 'disconnected',
        version: connected ? 2 : 1
      }
    })
  })
  await page.locator('.issue-trigger').first().click()
  const details = page.getByRole('dialog', { name: 'Revizyon kontrolü' })
  await details.getByRole('button', { name: 'Revizyonları kontrol et · Teamcenter' }).click()
  await expect(page.locator('.issue-trigger').first()).toContainText('✓ TC 3')
  const login = page.getByRole('dialog', { name: 'Connect to DocProof' })
  await details.getByRole('button', { name: 'Revizyonları kontrol et · DocProof' }).click()
  await login.locator('input').fill('fixture-session')
  await login.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(login).toBeHidden()
  await expect(details).toBeVisible()
  await expect(page.locator('.issue-trigger').first()).toContainText('≠ DP 4')
  expect(calls.tc).toEqual(['ATL-027-04', 'ATL-027-04'])
  expect(calls.dp).toEqual(['ATL-027-04'])
})

test('read-only users see recorded issues without lookup controls', async ({ page }) => {
  const calls = await openRegister(page, 'light', false)
  await expect(page.getByText('ATL-027-04').first()).toBeVisible()
  await expect(page.locator('.issue-trigger')).toHaveCount(0)
  expect(calls).toEqual({ dp: [], tc: [] })
})

test('a project with no issue providers displays recorded issues without lookup controls', async ({
  page
}) => {
  const calls = await openRegister(page, 'light', true, [], false)
  await expect(page.getByText('ATL-027-04').first()).toBeVisible()
  await expect(page.locator('.issue-trigger')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Revizyonları kontrol et' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Dışa aktar', exact: true })).toHaveCount(0)
  await page.getByText('ATL-027-04').first().click({ button: 'right' })
  await expect(page.getByText('Çalışma alanını aç', { exact: true })).toBeVisible()
  await expect(page.getByText('Kapak sayfası oluştur')).toHaveCount(0)
  expect(calls).toEqual({ dp: [], tc: [] })
})

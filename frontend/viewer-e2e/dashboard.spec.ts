import { randomUUID } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'
import { dashboardSummary } from '../src/features/compliance/models/compdocDashboard.fixtures'
import type { ViewerDocument } from '../src/viewer/api'

for (const [width, theme] of [
  [1440, 'light'],
  [1440, 'dark'],
  [390, 'light'],
  [390, 'dark']
] as const) {
  test(`standalone dashboard, drill-down and refresh at ${width}px in ${theme}`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.emulateMedia({ colorScheme: theme })
    const session = randomUUID()
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    const queries: string[] = []
    let returnAesaRows!: () => void
    const aesaRowsReady = new Promise<void>((resolve) => {
      returnAesaRows = resolve
    })
    const source = {
      projects: [
        { slug: 'ozgur', name: 'OZGUR', has_tc_certificate: true },
        { slug: 'aesa', name: 'AESA' }
      ],
      source_kind: 'backup',
      read_at: '2026-11-25T09:00:00Z',
      warning: ''
    }
    const summary = dashboardSummary()
    summary.panels[0].panel_id = '21'
    summary.panels[1].panel_id = '21'
    summary.data_quality.issue_count = 1
    summary.data_quality.blank_cover_page = 1
    const first: ViewerDocument = {
      id: summary.risk.priorities[0].document_id,
      document_name: 'Read-only document',
      document_no: 'DOC-01',
      status: 'to_be_issued',
      panel: 'Controls, Systems',
      panel_id: '23',
      panel_memberships: [
        { id: '23', panel: 'Controls', atas: ['34'] },
        { id: '21', panel: 'Systems', atas: ['27'] }
      ],
      unassigned_atas: ['99'],
      ata: '27, 34, 99',
      cat: 'A',
      trimmed_cat: 'A',
      delivery_bucket: 'delayed',
      risk_level: 'high',
      quality_issues: [],
      moc: '0',
      document_issue: '2',
      cover_page_no: 'C1',
      cover_page_issue: '1',
      target_date: '2026-11-25',
      revised_target_date: null,
      release_date: null,
      next_action_due_date: null
    }
    const rows = [
      first,
      {
        ...first,
        id: randomUUID(),
        document_name: 'Other ATA',
        panel: 'Systems',
        panel_id: '21',
        panel_memberships: [{ id: '21', panel: 'Systems', atas: ['28'] }],
        unassigned_atas: [],
        ata: '28',
        delivery_bucket: 'delayed',
        risk_level: 'medium',
        cover_page_no: '',
        quality_issues: ['blank_cover_page'],
        trimmed_cat: 'B',
        document_no: 'DOC-02'
      }
    ]
    let failRefresh = false
    const unexpected: string[] = []
    const dist = resolve('dist-viewer')

    await page.route('**/*', async (route) => {
      const req = route.request()
      const { origin, pathname, search } = new URL(req.url())
      if (origin === 'http://127.0.0.1:28754') {
        if (pathname === '/ui/test/') {
          const index = await readFile(resolve(dist, 'index.html'), 'utf-8')
          return route.fulfill({
            contentType: 'text/html',
            body: index.replace('__DASHBOARD_SESSION__', session)
          })
        }
        if (/^\/assets\/[\w.-]+\.(js|css|webp)$/.test(pathname))
          return route.fulfill({ path: resolve(dist, pathname.slice(1)) })
        if (
          pathname.startsWith('/viewer/') &&
          !search &&
          req.headers()['x-dashboard-session'] === session
        ) {
          queries.push(`${req.method()} ${pathname}`)
          if (pathname === '/viewer/projects') return route.fulfill({ json: source })
          if (pathname === '/viewer/refresh' && req.method() === 'POST')
            return failRefresh
              ? route.fulfill({ status: 409, json: { detail: 'Ağ yedeğine erişilemiyor.' } })
              : route.fulfill({ json: { ...source, read_at: '2026-11-25T09:10:00Z' } })
          if (pathname.endsWith('/dashboard'))
            return route.fulfill({ json: { ...summary, project: pathname.split('/')[3] } })
          if (pathname === '/viewer/projects/ozgur/tc-certificate')
            return route.fulfill({ contentType: 'application/pdf', body: '%PDF-1.4\n%%EOF\n' })
          if (pathname === '/viewer/projects/aesa/documents') {
            await aesaRowsReady
            return route.fulfill({ json: [] })
          }
          if (pathname.endsWith('/documents')) return route.fulfill({ json: rows })
        }
      }
      unexpected.push(pathname)
      await route.abort()
    })

    await page.goto('/ui/test/')
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('25.11.2026 12:00:00')
    const family = page.getByRole('button', { name: 'Özgür', exact: true })
    await expect(family).toBeVisible()
    await expect(family.getByText('TC Sertifikası')).toHaveCount(0)
    await expect(family).toHaveCSS('color-scheme', theme)
    await expect(family.getByText('Özgür', { exact: true })).toHaveCSS(
      'color',
      'rgb(255, 255, 255)'
    )
    await expect
      .poll(() => family.locator('img').evaluate((img: HTMLImageElement) => img.naturalWidth))
      .toBeGreaterThan(0)
    expect(queries).toEqual(['GET /viewer/projects'])
    await family.press('Enter')
    const picker = page.getByRole('dialog', { name: 'Özgür' })
    await expect(
      picker.getByRole('link', { name: 'OZGUR', exact: true })
    ).toHaveAccessibleDescription('TC sertifikalı proje')
    await expect(
      picker.getByRole('link', { name: 'AESA', exact: true })
    ).toHaveAccessibleDescription('')
    await picker.getByRole('link', { name: 'OZGUR', exact: true }).click()
    await expect(
      page.getByRole('heading', { name: 'OZGUR · Certification Dashboard' })
    ).toBeVisible()
    const certificateAction = page.getByRole('button', { name: 'TC sertifikasını indir' })
    const certificateDownload = page.waitForEvent('download')
    await certificateAction.press('Enter')
    expect((await certificateDownload).suggestedFilename()).toBe('ozgur-tc-certificate.pdf')
    await expect(page.getByText('Active documents', { exact: true })).toBeVisible()
    await expect(page.locator('.dashboard-grid + .panel-breakdown')).toBeVisible()
    await page.getByRole('button', { name: 'Refresh', exact: true }).click()
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('12:10:00')
    expect(queries.slice(-2)).toEqual([
      'POST /viewer/refresh',
      'GET /viewer/projects/ozgur/dashboard'
    ])
    failRefresh = true
    await page.getByRole('button', { name: 'Refresh', exact: true }).click()
    await expect(page.getByText('Ağ yedeğine erişilemiyor.', { exact: false })).toBeVisible()
    await expect(page.getByText('Active documents', { exact: true })).toBeVisible()
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('12:10:00')
    failRefresh = false
    await page.getByRole('tab', { name: 'ATA based' }).click()
    await page.getByRole('row', { name: 'Focus Systems · 27', exact: true }).press('Enter')
    await page.getByRole('link', { name: 'Delayed', exact: true }).click()
    await expect(certificateAction).toHaveCount(0)
    await expect(page).toHaveURL(/dashboard_panel_id=21/)
    await expect(page).toHaveURL(/dashboard_ata=27/)
    const firstDocument = page.getByRole('button', { name: first.document_name })
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    const search = page.getByRole('textbox', { name: 'Ad veya numara ara' })
    await search.fill('DOC-02')
    await expect(firstDocument).toHaveCount(0)
    await search.fill('doc-01')
    await expect(firstDocument).toBeVisible()
    await search.fill('read-only')
    await firstDocument.click()
    const detail = page.getByRole('dialog')
    await expect(detail).toContainText('25.11.2026')
    await expect(detail).toContainText('DOC-01')
    await expect(detail).toContainText('Controls · 34')
    await expect(detail).toContainText('Systems · 27')
    await expect(
      detail.getByText('Paneli atanmamış ATA').locator('xpath=following-sibling::dd[1]')
    ).toHaveText('99')
    for (const [label, value] of [
      ['Doküman revizyonu', '2'],
      ['Kapak revizyonu', '1']
    ]) {
      await expect(
        detail.getByText(label, { exact: true }).locator('xpath=following-sibling::dd[1]')
      ).toHaveText(value)
    }
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Yenile' }).click()
    await expect
      .poll(() => queries.slice(-2))
      .toEqual(['POST /viewer/refresh', 'GET /viewer/projects/ozgur/documents'])
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByRole('link', { name: 'A', exact: true }).click()
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByRole('link', { name: '1 blank cover page' }).click()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toBeVisible()
    await expect(firstDocument).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.locator('.risk-summary a').filter({ hasText: /^High/ }).click()
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByText('Synthetic overdue document', { exact: true }).click()
    await page.getByRole('button', { name: 'Review document' }).click()
    await expect(detail).toContainText(first.document_name)
    await expect(detail).toContainText('DOC-01')
    await page.keyboard.press('Escape')
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true)
    await page.getByRole('link', { name: 'Proje seçimi' }).click()
    await family.click()
    await picker.getByRole('link', { name: 'AESA', exact: true }).click()
    await expect.poll(() => queries.at(-1)).toBe('GET /viewer/projects/aesa/documents')
    await expect(firstDocument).toHaveCount(0)
    returnAesaRows()
    await expect(page.getByText('0 doküman', { exact: true })).toBeVisible()
    source.projects = []
    await page.getByRole('button', { name: 'Yenile' }).click()
    await expect(page.getByText('Kaynakta görüntülenebilecek proje bulunamadı.')).toBeVisible()
    await expect(page.getByRole('link', { name: 'Dashboard', exact: true })).toHaveCount(0)
    expect(await page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0])
    expect(page.url().includes(session)).toBe(false)
    expect(errors).toEqual([])
    expect(unexpected).toEqual([])
  })
}

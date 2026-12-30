import { projectImageBase64, projectImageKey } from '../fixtures/projectArtwork'
import { randomUUID } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'
import { checkDashboardDownloads } from '../e2e/dashboardPng'
import { checkBurndownDetail } from '../e2e/burndown'
import { dashboardRiskPage, dashboardSummary } from '../fixtures/compdocDashboard.fixtures'
import type { ViewerDocument } from '../../src/viewer/api'

for (const [width, theme] of [
  [1440, 'light'],
  [1440, 'dark'],
  [1280, 'light'],
  [1280, 'dark'],
  [390, 'light'],
  [390, 'dark']
] as const) {
  test(`standalone dashboard and document drill-down at ${width}px in ${theme}`, async ({
    page: pickerPage,
    context
  }, testInfo) => {
    let page = pickerPage
    await page.setViewportSize({ width, height: 900 })
    await page.emulateMedia({ colorScheme: theme })
    const session = randomUUID()
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    let savedTheme = 'system'
    const queries: string[] = []
    let returnAesaRows!: () => void
    const aesaRowsReady = new Promise<void>((resolve) => {
      returnAesaRows = resolve
    })
    const source = {
      projects: [
        {
          slug: 'blok30',
          office: true,
          name: 'Blok 30',
          has_tc_certificate: true,
          selection: {
            order: 11,
            artwork: projectImageKey,
            label: 'Blok 30',
            group: { key: 'ozgur', label: 'Özgür' }
          }
        },
        {
          slug: 'aesa',
          office: false,
          name: 'AESA',
          selection: {
            order: 14,
            artwork: projectImageKey,
            label: 'AESA',
            group: { key: 'ozgur', label: 'Özgür' }
          }
        },
        {
          slug: 'bkm',
          office: false,
          name: 'BKM',
          selection: { order: 17, label: 'BKM', group: null }
        },
        {
          slug: 'hrj',
          office: false,
          name: 'HRJ',
          selection: {
            order: 1,
            artwork: projectImageKey,
            label: 'HRJ',
            group: { key: 'hurjet', label: 'Hürjet' }
          }
        },
        {
          slug: 'ogm_sah_10_ton_gmh',
          office: false,
          name: 'OGM SAH / 10 TON GMH',
          selection: {
            order: 10,
            artwork: projectImageKey,
            label: 'OGM SAH / 10 TON GMH',
            group: null
          }
        }
      ],
      source_kind: 'backup',
      read_at: '2026-11-25T09:00:00Z',
      warning: ''
    }
    await page.setContent(
      '<h1>TC certificate</h1><p style="break-before: page">Certificate appendix</p>'
    )
    const certificatePdf = await page.pdf()
    const summary = dashboardSummary()
    summary.certification_targets = { version: 1, tc_date: '2026-07-28', stc_date: '2026-08-05' }
    summary.total = 100
    summary.publication.not_issued = {
      total: 100,
      cat_counts: { A: 60, B: 28, C: 5, D: 3, E: 2, F: 1, G: 1 },
      status_counts: { delayed: 94, expected: 5, missing_target: 1 }
    }
    summary.cat_counts = { A: 60, B: 28, C: 5, D: 3, E: 2, F: 1, G: 1 }
    const showLabels = new Map<string, boolean>([['bkm', true]])
    summary.timeline.revised_scheduled = [{ x: '10.07.2026', y: 0 }]
    summary.timeline.today = [{ x: '22.07.2026', y: 1 }]
    summary.timeline.actual = [{ x: '15.07.2026', y: 1 }, ...summary.timeline.today]
    summary.panels[0].panel_id = '21'
    summary.panels[1].panel_id = '21'
    summary.cover_page_groups = [{ cover_page_no: 'C1', analytics: summary.panels[0].analytics }]
    summary.data_quality.issue_count = 1
    summary.data_quality.blank_cover_page = 1
    const riskRows = [
      summary.risk.priorities[0],
      {
        ...summary.risk.priorities[0],
        document_id: randomUUID(),
        document_name: 'Medium risk document',
        level: 'medium' as const,
        score: 30
      }
    ]
    const first: ViewerDocument = {
      id: summary.risk.priorities[0].document_id,
      document_name: 'Read-only document',
      document_no: 'DOC-01',
      company: 'Alpha Systems',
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
      release_date: null
    }
    const rows = [
      first,
      {
        ...first,
        id: randomUUID(),
        document_name: 'Other ATA',
        company: 'Beta',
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
    const refreshedAt = '2026-11-25T09:20:00Z'
    const unexpected: string[] = []
    const dist = resolve('dist-viewer')

    await context.route('**/*', async (route) => {
      const req = route.request()
      const { origin, pathname, search, searchParams } = new URL(req.url())
      if (origin === 'http://127.0.0.1:28754') {
        if (pathname === '/ui/test/') {
          const index = await readFile(resolve(dist, 'index.html'), 'utf-8')
          return route.fulfill({
            contentType: 'text/html',
            headers: {
              'Content-Security-Policy':
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
            },
            body: index.replace('__DASHBOARD_SESSION__', session)
          })
        }
        if (/^\/assets\/[\w.-]+\.(js|css|ico|webp|bcmap|pfb|ttf)$/.test(pathname))
          return route.fulfill({ path: resolve(dist, pathname.slice(1)) })
        if (
          pathname.startsWith('/viewer/') &&
          (!search || pathname.endsWith('/risks')) &&
          req.headers()['x-dashboard-session'] === session
        ) {
          queries.push(`${req.method()} ${pathname}`)
          if (pathname === '/viewer/theme') {
            if (req.method() === 'POST') savedTheme = req.postDataJSON().theme
            return route.fulfill({ json: { theme: savedTheme } })
          }
          if (pathname === '/viewer/projects/ogm_sah_10_ton_gmh/artwork')
            return route.fulfill({ status: 404 })
          if (
            [
              '/viewer/projects/hrj/artwork',
              '/viewer/projects/blok30/artwork',
              '/viewer/projects/aesa/artwork'
            ].includes(pathname)
          )
            return route.fulfill({
              body: Buffer.from(projectImageBase64, 'base64'),
              contentType: 'image/webp'
            })
          if (pathname === '/viewer/projects') return route.fulfill({ json: source })
          if (/^\/viewer\/projects\/(blok30|bkm)\/settings$/.test(pathname)) {
            const slug = pathname.split('/')[3]
            if (req.method() === 'POST') showLabels.set(slug, req.postDataJSON().show_slice_labels)
            return route.fulfill({ json: { show_slice_labels: showLabels.get(slug) ?? false } })
          }
          if (pathname === '/viewer/refresh' && req.method() === 'POST')
            return failRefresh
              ? route.fulfill({ status: 409, json: { detail: 'Ağ yedeğine erişilemiyor.' } })
              : route.fulfill({ json: { ...source, read_at: refreshedAt } })
          if (pathname.endsWith('/presentation'))
            return route.fulfill({
              json: {
                summary: { ...summary, project: pathname.split('/')[3] },
                overdue: [],
                assignments: [],
                can_view_assignments: false
              }
            })
          if (pathname.endsWith('/dashboard'))
            return route.fulfill({ json: { ...summary, project: pathname.split('/')[3] } })
          if (pathname.endsWith('/risks')) {
            return route.fulfill({
              json: dashboardRiskPage(riskRows, {
                page: Number(searchParams.get('page')),
                level: searchParams.get('level'),
                pageSize: 1
              })
            })
          }
          if (pathname === '/viewer/projects/blok30/tc-certificate')
            return route.fulfill({ contentType: 'application/pdf', body: certificatePdf })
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
    await expect(page).toHaveURL('/ui/test/#/')
    await expect(page.locator('link[rel="icon"]')).toHaveAttribute(
      'href',
      /^\/assets\/favicon-[\w-]+\.ico$/
    )
    await expect(page.locator('.project-label')).toHaveText([
      'Hürjet · HRJ',
      'OGM SAH / 10 TON GMH',
      'Özgür',
      'BKM'
    ])
    const bkm = page.getByRole('link', { name: 'BKM', exact: true })
    await expect(bkm.locator('.artwork svg')).toBeVisible()
    await expect(bkm.locator('img')).toHaveCount(0)
    const ogm = page.getByRole('link', { name: 'OGM SAH / 10 TON GMH', exact: true })
    await expect(ogm.locator('.artwork svg')).toBeVisible()
    await expect(ogm.locator('img')).toHaveCount(0)
    const customArtwork = page
      .getByRole('link', { name: 'Hürjet · HRJ', exact: true })
      .locator('img')
    await expect(customArtwork).toHaveCSS('object-fit', 'contain')
    await expect(customArtwork).toHaveAttribute('alt', '')
    await expect(customArtwork).toHaveAttribute('src', /^blob:/)
    await customArtwork.evaluate((image: HTMLImageElement) => image.decode())
    const single = page.getByRole('link', { name: 'Hürjet · HRJ', exact: true })
    await expect(single).toHaveAttribute('href', /#\/hrj$/)
    await expect(single).toHaveAttribute('target', '_blank')
    await expect(single).not.toHaveAttribute('aria-haspopup', 'dialog')
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('25.11.2026 12:00:00')
    const family = page.getByRole('button', { name: 'Özgür', exact: true })
    await expect(family).toBeVisible()
    await expect(family.getByText('TC Sertifikası')).toHaveCount(0)
    await expect(family).toHaveCSS('color-scheme', theme)
    const appFont = await page.locator('html').evaluate((root) => getComputedStyle(root).fontFamily)
    expect(appFont).toMatch(/^v-sans,/)
    await expect(family).toHaveCSS('font-family', appFont)
    await family.hover()
    await expect(family.getByText('Özgür', { exact: true })).toHaveCSS(
      'text-decoration-line',
      'none'
    )
    await expect
      .poll(() => family.locator('img').evaluate((img: HTMLImageElement) => img.naturalWidth))
      .toBeGreaterThan(0)
    expect([...queries].sort()).toEqual([
      'GET /viewer/projects',
      'GET /viewer/projects/blok30/artwork',
      'GET /viewer/projects/hrj/artwork',
      'GET /viewer/projects/ogm_sah_10_ton_gmh/artwork',
      'GET /viewer/theme'
    ])
    await expect(page.getByRole('button', { name: 'Yenile', exact: true })).toHaveCount(0)
    const [standalone] = await Promise.all([pickerPage.waitForEvent('popup'), bkm.press('Enter')])
    await expect(standalone).toHaveURL(/\/ui\/test\/#\/bkm$/)
    await expect(
      standalone.getByRole('heading', { name: 'BKM · Certification Dashboard' })
    ).toBeVisible()
    await expect(standalone.locator('.slice-label text')).toHaveCount(10)
    await expect(standalone.getByRole('button', { name: 'Sunum oluştur' })).toHaveCount(0)
    await standalone.close()
    await family.press('Enter')
    const picker = page.getByRole('dialog', { name: 'Özgür' })
    await expect(
      picker.getByRole('link', { name: 'Blok 30', exact: true })
    ).toHaveAccessibleDescription('TC sertifikalı proje. Yeni sekmede açılır.')
    await expect(
      picker.getByRole('link', { name: 'AESA', exact: true })
    ).toHaveAccessibleDescription('Yeni sekmede açılır.')
    const projectCard = picker.getByRole('link', { name: 'Blok 30', exact: true })
    await expect(projectCard.locator('img')).toHaveJSProperty('naturalWidth', 1)
    await expect(
      picker.getByRole('link', { name: 'AESA', exact: true }).locator('img')
    ).toHaveJSProperty('naturalWidth', 1)
    await expect(projectCard).toHaveCSS('border-top-style', 'solid')
    await expect(projectCard).toHaveClass(/\bn-card\b/)
    // Both rectangles must be sampled after the modal's enter transition.
    await expect(picker).toHaveCSS('transform', 'none')
    const bounds = (await projectCard.boundingBox())!
    const aesaBounds = (await picker
      .getByRole('link', { name: 'AESA', exact: true })
      .boundingBox())!
    expect(bounds.x).toBeCloseTo(aesaBounds.x, 0)
    expect(bounds.width).toBeCloseTo(aesaBounds.width, 0)
    expect(aesaBounds.y).toBeGreaterThanOrEqual(bounds.y + bounds.height)
    const certificateActions = page.getByRole('button', { name: /^Tip sertifikasını önizle/ })
    const certificateAction = picker.getByRole('button', {
      name: 'Tip sertifikasını önizle: Blok 30',
      exact: true
    })
    await expect(certificateActions).toHaveCount(1)
    await expect(projectCard.getByRole('button')).toHaveCount(0)
    await projectCard.hover()
    await expect(projectCard.getByText('Blok 30', { exact: true })).toHaveCSS(
      'text-decoration-line',
      'none'
    )
    expect((await certificateAction.locator('svg').boundingBox())!.width).toBeGreaterThanOrEqual(24)
    const sheen = await certificateAction.evaluate((button) => {
      const animation = button
        .getAnimations({ subtree: true })
        .find(
          (candidate) =>
            candidate instanceof CSSAnimation &&
            candidate.animationName.startsWith('certificate-sheen')
        )
      if (!animation?.effect) return null
      const { delay, duration, iterations } = animation.effect.getTiming()
      const sample = (progress: number) => {
        animation.currentTime = delay + Number(duration) * progress
        const style = getComputedStyle(button, '::after')
        return { opacity: Number(style.opacity), transform: style.transform }
      }
      animation.pause()
      const start = sample(0.05)
      const end = sample(0.09)
      const rest = sample(0.5)
      animation.play()
      return { duration, repeats: iterations === Infinity, start, end, rest }
    })
    expect(sheen).not.toBeNull()
    expect(sheen!.duration).toBe(9000)
    expect(sheen!.repeats).toBe(true)
    expect(sheen!.start.opacity).toBeGreaterThan(0)
    expect(sheen!.end.transform).not.toBe(sheen!.start.transform)
    expect(sheen!.rest.opacity).toBe(0)
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' })
    expect(
      await certificateAction.evaluate(
        (button) => getComputedStyle(button, '::after').animationName
      )
    ).toBe('none')
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' })
    await certificateAction.press('Enter')
    const preview = page.getByRole('dialog', { name: 'Tip sertifikası' })
    await expect(preview.getByRole('img', { name: 'Tip sertifikası sayfa 1' })).toBeVisible()
    expect(queries.slice(-1)).toEqual(['GET /viewer/projects/blok30/tc-certificate'])
    await preview.getByRole('button', { name: 'Sonraki sayfa' }).click()
    await expect(preview.getByRole('img', { name: 'Tip sertifikası sayfa 2' })).toBeVisible()
    const certificateDownload = page.waitForEvent('download')
    await preview.getByRole('button', { name: 'İndir', exact: true }).click()
    expect((await certificateDownload).suggestedFilename()).toBe('blok30-tc-certificate.pdf')
    await page.keyboard.press('Escape')
    await expect(preview).toBeHidden()
    await expect(picker).toBeVisible()
    await expect(certificateAction).toBeFocused()
    const [dashboard] = await Promise.all([
      pickerPage.waitForEvent('popup'),
      projectCard.press('Enter')
    ])
    page = dashboard
    dashboard.on('pageerror', (error) => errors.push(error.message))
    await dashboard.setViewportSize({ width, height: 900 })
    await dashboard.emulateMedia({ colorScheme: theme })
    await expect(pickerPage).toHaveURL('/ui/test/#/')
    await expect(picker).toBeVisible()
    await expect(dashboard).toHaveURL(/\/ui\/test\/#\/blok30$/)
    expect(await dashboard.evaluate(() => window.opener === null)).toBe(true)
    await expect(
      page.getByRole('heading', { name: 'Blok 30 · Certification Dashboard' })
    ).toBeVisible()
    await expect(page.getByRole('button', { name: /^Tip sertifikasını önizle/ })).toHaveCount(0)
    await expect(preview).toBeHidden()
    await expect(page.getByText('Toplam doküman', { exact: true })).toBeVisible()
    await page.getByText('Yönetici özeti', { exact: true }).click()
    await expect(page.locator('.metrics .metric')).toHaveCount(5)
    await expect(page.locator('.executive')).toContainText('Panel durumu')
    await expect(page.locator('.dashboard-grid')).toHaveCount(0)
    await expect(page.locator('.risk-card')).toBeVisible()
    await expect(page.locator('.quality-link')).toHaveCount(1)
    expect(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth)).toBe(true)
    if (width === 1440 && theme === 'light') {
      await page.getByRole('button', { name: 'Sunum oluştur' }).click()
      const download = page.waitForEvent('download')
      await page.getByRole('button', { name: 'PPTX indir' }).click()
      expect((await download).suggestedFilename()).toMatch(/\.pptx$/)
    }
    await page.getByText('Detaylı pano', { exact: true }).click()
    await expect(page.getByText('Overdue actions', { exact: true })).toHaveCount(0)
    await expect(page.getByText('Document release status', { exact: true })).toBeVisible()
    await expect(page.getByText('12 days late', { exact: true })).toBeVisible()
    await expect(page.getByText('Revised plan · 10.07.2026', { exact: true })).toBeVisible()
    await expect(page.locator('.dashboard-grid + .panel-breakdown')).toBeVisible()
    const distributions = page.locator('.dashboard-column .dashboard-card')
    const labels = distributions.locator('.slice-label text')
    await expect(labels).toHaveCount(0)
    const canvasSizes = () =>
      distributions
        .locator('canvas')
        .evaluateAll((nodes) => nodes.map((node) => [node.clientWidth, node.clientHeight]))
    const before = await canvasSizes()
    await expect(page.getByRole('group', { name: 'Remaining today' })).toContainText('Actual 1')
    await expect(page.getByText('TC · 28.07.2026', { exact: true })).toBeVisible()
    await expect(page.getByText('STC · 05.08.2026', { exact: true })).toBeVisible()
    await checkBurndownDetail(page, testInfo)
    await page.getByRole('button', { name: 'Ayarlar', exact: true }).click()
    const toggle = page.getByRole('switch', { name: 'Pasta grafiklerde değerleri göster' })
    await toggle.press('Space')
    await expect.poll(() => showLabels.get('blok30')).toBe(true)
    const themeSelect = page.locator('[aria-labelledby="viewer-theme"]')
    const otherTheme = theme === 'dark' ? 'light' : 'dark'
    await themeSelect.click()
    await page.getByText(otherTheme === 'dark' ? 'Koyu' : 'Açık', { exact: true }).click()
    await expect.poll(() => savedTheme).toBe(otherTheme)
    await expect(page.locator('html')).toHaveAttribute('data-theme', otherTheme)
    await themeSelect.click()
    await page.getByText('Sistem', { exact: true }).click()
    await expect.poll(() => savedTheme).toBe('system')
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    await page.keyboard.press('Escape')
    await expect(toggle).toBeHidden()
    await expect(labels).toHaveCount(10)
    await checkDashboardDownloads(page, testInfo, theme, width)
    expect(await canvasSizes()).toEqual(before)
    for (const chart of await distributions.locator('.chart-stage').all()) {
      const bounds = (await chart.boundingBox())!
      const boxes = await chart
        .locator('.slice-label text')
        .evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().toJSON()))
      for (const [i, box] of boxes.entries()) {
        expect(box.left).toBeGreaterThanOrEqual(bounds.x)
        expect(box.top).toBeGreaterThanOrEqual(bounds.y)
        expect(box.right).toBeLessThanOrEqual(bounds.x + bounds.width)
        expect(box.bottom).toBeLessThanOrEqual(bounds.y + bounds.height)
        for (const other of boxes.slice(i + 1)) {
          expect(
            box.right <= other.left ||
              other.right <= box.left ||
              box.bottom <= other.top ||
              other.bottom <= box.top
          ).toBe(true)
        }
      }
    }
    await distributions.last().screenshot({ path: testInfo.outputPath('cat-labels.png') })
    const graphBox = (await page.locator('.dashboard-grid').boundingBox())!
    const burndownBox = (await page
      .locator('.dashboard-grid .chart-card')
      .filter({ hasText: 'Schedule and delivery burndown' })
      .boundingBox())!
    const statusBox = (await distributions.first().boundingBox())!
    const catBox = (await distributions.last().boundingBox())!
    const flowBox = (await page.locator('.dashboard-grid .metric-card').boundingBox())!
    if (width === 390) {
      expect(burndownBox.y).toBeGreaterThanOrEqual(catBox.y + catBox.height)
      expect(burndownBox.width).toBeCloseTo(graphBox.width, 0)
    } else {
      expect(burndownBox.y).toBeCloseTo(statusBox.y, 0)
      expect(burndownBox.x).toBeGreaterThan(statusBox.x + statusBox.width)
    }
    expect(flowBox.y).toBeGreaterThanOrEqual(burndownBox.y + burndownBox.height)
    expect(flowBox.x).toBeCloseTo(burndownBox.x, 0)
    await expect(page.getByRole('button', { name: 'Refresh', exact: true })).toHaveCount(0)
    await page.getByRole('tab', { name: 'ATA based' }).click()
    await page.getByRole('row', { name: 'Focus Systems · 27', exact: true }).press('Enter')
    await page.getByRole('link', { name: 'Delayed', exact: true }).click()
    await expect(page.getByRole('button', { name: /^Tip sertifikasını önizle/ })).toHaveCount(0)
    await expect(page).toHaveURL(/dashboard_panel_id=21/)
    await expect(page).toHaveURL(/dashboard_ata=27/)
    const firstDocument = page.getByRole('button', { name: first.document_name })
    await expect(firstDocument).toBeVisible()
    await expect(
      page.locator('tr').filter({ has: firstDocument }).locator('.compdoc-status-dot')
    ).toHaveCSS('background-color', 'rgb(255, 192, 0)')
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    const search = page.getByRole('textbox', { name: 'Ad, numara veya şirket ara' })
    const company = page.getByRole('textbox', { name: 'Şirkete göre filtrele' })
    await expect(page.getByRole('cell', { name: first.company })).toBeVisible()
    await search.fill('alpha')
    await expect(firstDocument).toBeVisible()
    await company.fill('Beta')
    await expect(page.getByText('0 doküman', { exact: true })).toBeVisible()
    await company.clear()
    await search.fill('DOC-02')
    await expect(firstDocument).toHaveCount(0)
    await search.fill('doc-01')
    await expect(firstDocument).toBeVisible()
    await search.fill('read-only')
    await firstDocument.click()
    const detail = page.getByRole('dialog')
    await expect(detail).toContainText('25.11.2026')
    await expect(detail).toContainText('Tasarım')
    await expect(detail).toContainText('DOC-01')
    await expect(detail).toContainText('Controls · 34')
    await expect(detail).toContainText('Systems · 27')
    await expect(
      detail.getByText('Paneli atanmamış ATA').locator('xpath=following-sibling::dd[1]')
    ).toHaveText('99')
    for (const [label, value] of [
      ['Şirket', first.company],
      ['Doküman revizyonu', '2'],
      ['Kapak revizyonu', '1']
    ]) {
      await expect(
        detail.getByText(label, { exact: true }).locator('xpath=following-sibling::dd[1]')
      ).toHaveText(value)
    }
    await page.keyboard.press('Escape')
    failRefresh = true
    await page.getByRole('button', { name: 'Yenile' }).click()
    await expect(page.getByText('Ağ yedeğine erişilemiyor.', { exact: false })).toBeVisible()
    await expect(firstDocument).toBeVisible()
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('12:00:00')
    failRefresh = false
    source.read_at = refreshedAt
    await page.getByRole('button', { name: 'Yenile' }).click()
    await expect
      .poll(() => queries.slice(-2))
      .toEqual(['POST /viewer/refresh', 'GET /viewer/projects/blok30/documents'])
    await expect(page.getByText('Son okuma', { exact: false })).toContainText('12:20:00')
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    const restoredRow = page.getByRole('row', { name: 'Focus Systems · 27', exact: true })
    await expect(restoredRow).toHaveAttribute('aria-selected', 'true')
    await restoredRow.press('Enter')
    await expect(labels).toHaveCount(10)
    await page.getByRole('tab', { name: 'Cover Page Number' }).click()
    await page.getByRole('row', { name: 'Focus Systems · 27, 28', exact: true }).press('Enter')
    await page.getByRole('link', { name: 'Delayed', exact: true }).click()
    await expect(page).toHaveURL(/dashboard_panel=Systems/)
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toBeVisible()
    await company.fill('beta')
    await expect(firstDocument).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Other ATA' })).toBeVisible()
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByRole('row', { name: 'Focus Systems · 27, 28', exact: true }).press('Enter')
    await page.locator('.category-tabs').getByRole('tab', { name: 'Not issued' }).click()
    await page.getByRole('link', { name: 'A', exact: true }).click()
    await expect(page).toHaveURL(/dashboard_delivery=remaining/)
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByText('Yönetici özeti', { exact: true }).click()
    await page.getByRole('link', { name: '1 Kapak numarası eksik' }).click()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toBeVisible()
    await expect(firstDocument).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByText('Yönetici özeti', { exact: true }).click()
    await page.locator('.risk-summary a').filter({ hasText: /^High/ }).click()
    await expect(firstDocument).toBeVisible()
    await expect(page.getByRole('button', { name: 'Other ATA' })).toHaveCount(0)
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
    await page.getByText('Yönetici özeti', { exact: true }).click()
    const riskCard = page.locator('.risk-card')
    await expect(riskCard.getByText('Showing 1–1 of 2')).toBeVisible()
    await riskCard.getByRole('button', { name: 'Next page' }).click()
    await expect(riskCard.getByText('Showing 2–2 of 2')).toBeVisible()
    await expect(riskCard.getByText('Medium risk document', { exact: true })).toBeVisible()
    await riskCard.locator('.n-base-selection').click()
    await page.getByText('High risk', { exact: true }).click()
    await expect(riskCard.getByText('Showing 1–1 of 1')).toBeVisible()
    await page.getByText('Synthetic overdue document', { exact: true }).click()
    await page.getByRole('button', { name: 'Review document' }).click()
    await expect(detail).toContainText(first.document_name)
    await expect(detail).toContainText('DOC-01')
    await page.keyboard.press('Escape')
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    ).toBe(true)
    await page.getByRole('link', { name: 'Proje seçimi' }).click()
    await expect(page.getByRole('button', { name: 'Özgür', exact: true })).toBeVisible()
    await expect(page.getByRole('link', { name: /Son proje/ })).toHaveCount(0)
    await page.getByRole('button', { name: 'Özgür', exact: true }).click()
    await page
      .getByRole('dialog', { name: 'Özgür' })
      .getByRole('link', { name: 'AESA', exact: true })
      .click()
    await expect.poll(() => queries.at(-1)).toBe('GET /viewer/projects/aesa/documents')
    await expect(firstDocument).toHaveCount(0)
    returnAesaRows()
    await expect(page.getByText('0 doküman', { exact: true })).toBeVisible()
    source.projects = source.projects.filter((item) => item.slug === 'blok30')
    await page.goto('/ui/test/#/')
    await page.reload()
    await expect(page).toHaveURL('/ui/test/#/blok30')
    await page.getByRole('link', { name: 'Proje seçimi' }).click()
    await expect(page).toHaveURL('/ui/test/#/?picker=1')
    await expect(page.getByRole('link', { name: /Blok 30/ })).toBeVisible()
    source.projects = []
    await page.reload()
    await expect(page.getByText('Kaynakta görüntülenebilecek proje bulunamadı.')).toBeVisible()
    await expect(page.getByRole('link', { name: 'Dashboard', exact: true })).toHaveCount(0)
    expect(await page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0])
    expect(page.url().includes(session)).toBe(false)
    expect(errors).toEqual([])
    expect(unexpected).toEqual([])
  })
}

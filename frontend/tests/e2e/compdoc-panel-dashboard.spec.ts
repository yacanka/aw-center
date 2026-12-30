import { projectImageBase64, projectImageKey } from '../fixtures/projectArtwork'
import { expect, test, type Page, type TestInfo } from '@playwright/test'
import { checkDashboardDownloads } from './dashboardPng'
import { checkBurndownDetail } from './burndown'
import {
  dashboardAnalytics,
  dashboardRiskPage,
  dashboardSummary
} from '../fixtures/compdocDashboard.fixtures'

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1280, 1440]) {
    test(`panel breakdown modes inherit ${theme} theme at ${width}px`, async ({
      page
    }, testInfo) => {
      const listQueries: URLSearchParams[] = []
      const source = dashboardAnalytics().risk.priorities[0]
      const riskRows = (['very_high', 'high', 'medium', 'low'] as const).map((level, index) => ({
        ...source,
        document_id: `priority-${index}`,
        document_name: `Risk level ${index}`,
        level,
        score: [100, 80, 30, 20][index],
        signals: [{ ...source.signals[0], points: [100, 80, 30, 20][index] }]
      }))
      let hasCertificate = false
      const targets = { version: 1, tc_date: '2026-07-28', stc_date: '2026-08-05' }
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await page.setContent('<h1>TC certificate</h1>')
      const certificatePdf = await page.pdf()
      await page.context().route('**/api/**', async (route) => {
        const { pathname: path, searchParams } = new URL(route.request().url())
        if (!path.startsWith('/api/')) return route.fallback()
        let body: unknown = { count: 0, results: [], next: null, previous: null }
        if (path === '/api/session/')
          body = {
            state: 'authenticated',
            user: {
              id: 1,
              username: 'panel-test',
              is_active: true,
              is_staff: false,
              is_superuser: true
            }
          }
        else if (path === '/api/users/preferences/')
          body = { theme, language: 'en', has_particles: false }
        else if (path === '/api/projects/items/bkm/artwork/')
          return route.fulfill({
            body: Buffer.from(projectImageBase64, 'base64'),
            contentType: 'image/webp'
          })
        else if (path === '/api/projects/')
          body = [
            {
              slug: 'mmu',
              name: 'MMU',
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'manager', jira: null, organization: null },
              selection: { order: 0, label: 'MMU', group: null },
              has_tc_certificate: hasCertificate
            },
            {
              slug: 'bkm',
              name: 'BKM',
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'manager', jira: null, organization: null },
              selection: { order: 17, artwork: projectImageKey, label: 'BKM', group: null }
            }
          ]
        else if (path === '/api/projects/overview/') {
          expect(route.request().method()).toBe('GET')
          body = [
            {
              slug: 'mmu',
              name: 'MMU',
              enabled: true,
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'manager', jira: null, organization: null },
              configuration: {}
            }
          ]
        } else if (path.endsWith('/dashboard/tc-certificate/'))
          return route.fulfill({ contentType: 'application/pdf', body: certificatePdf })
        else if (path.endsWith('/compliance-documents/dashboard/')) {
          const summary = dashboardSummary('mmu')
          summary.statuses = [{ value: 'airworthiness_review', label: 'Airworthiness Review' }]
          summary.panels[0].panel_id = '21'
          summary.panels[0].analytics.cat_counts = { '': 1 }
          summary.panels[0].analytics.publication.not_issued.cat_counts = { '': 1 }
          summary.cover_page_groups = [{ cover_page_no: 'CP-1', analytics: dashboardAnalytics(2) }]
          const structures = {
            id: 'panel-3',
            panel: 'Structures',
            ata: '53',
            analytics: dashboardAnalytics(4, 7)
          }
          const overview = dashboardAnalytics(7, 27)
          overview.timeline.revised_scheduled = [{ x: '10.07.2026', y: 0 }]
          overview.timeline.today = [{ x: '22.07.2026', y: 2 }]
          overview.timeline.actual = [{ x: '15.07.2026', y: 2 }, ...overview.timeline.today]
          overview.cat_counts.B = 0
          overview.publication.issued.status_counts.authority_review = 0
          overview.publication.not_issued.status_counts.expected = 0
          overview.unissued_moc_counts['2'] = 0
          overview.risk.counts = { very_high: 1, high: 1, medium: 1, low: 4 }
          overview.risk.at_risk_count = 4
          overview.risk.average_score = 32.9
          overview.risk.max_score = 100
          overview.risk.priorities = riskRows.slice(0, 1)
          body = {
            ...summary,
            ...overview,
            certification_targets: targets,
            panels: [...summary.panels, structures],
            panel_groups: [...summary.panel_groups, { ...structures, id: 'panel:Structures' }]
          }
        } else if (path.endsWith('/dashboard/presentation/')) {
          body = {
            summary: dashboardSummary('mmu'),
            overdue: [],
            assignments: [],
            can_view_assignments: true
          }
        } else if (path.endsWith('/compliance-documents/dashboard/risks/')) {
          body = dashboardRiskPage(riskRows, {
            page: Number(searchParams.get('page')),
            level: searchParams.get('level'),
            pageSize: 2
          })
        } else if (path.endsWith('/compliance-documents/fields/')) {
          body = { schema_version: 5, project: 'mmu', fields: [] }
        } else if (path.endsWith('/compliance-documents/options/')) {
          body = {
            count: 1,
            results: [{ id: 21, name: 'Systems', ata: '27', label: 'Systems' }],
            next: null,
            previous: null
          }
        } else if (path.endsWith('/compliance-documents/')) {
          listQueries.push(searchParams)
        } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
        return route.fulfill({ json: body })
      })

      await page.goto('/app/compdocs/home')
      const bkmArtwork = page.getByRole('link', { name: 'BKM', exact: true }).locator('img')
      await expect(bkmArtwork).toHaveCSS('object-fit', 'contain')
      const cornerAlpha = await bkmArtwork.evaluate(async (image: HTMLImageElement) => {
        await image.decode()
        const canvas = document.createElement('canvas')
        canvas.width = canvas.height = 1
        const context = canvas.getContext('2d')!
        context.drawImage(image, 0, 0, 1, 1, 0, 0, 1, 1)
        return context.getImageData(0, 0, 1, 1).data[3]
      })
      expect(cornerAlpha).toBe(0)
      const projectCard = page.getByRole('link', { name: 'MMU', exact: true })
      const certificateAction = page.getByRole('button', {
        name: 'Tip sertifikasını önizle: MMU',
        exact: true
      })
      await expect(projectCard).toBeVisible()
      await expect(certificateAction).toHaveCount(0)
      await projectCard.hover()
      await expect(projectCard.getByText('MMU', { exact: true })).toHaveCSS(
        'text-decoration-line',
        'none'
      )
      const refresh = page.getByRole('button', { name: 'Refresh', exact: true })
      await expect(refresh).toHaveCount(0)
      await page.getByRole('button', { name: 'Quick command' }).click()
      const commands = page.getByRole('combobox', { name: 'Search application commands' })
      await commands.fill('Projeler')
      await commands.press('Enter')
      await expect(page).toHaveURL(/\/app\/projects$/)
      await page.getByText('Overview', { exact: true }).click()
      await expect(page.getByText('MMU', { exact: true })).toBeVisible()
      hasCertificate = true
      await refresh.click()
      await expect(refresh).toBeEnabled()
      await page.getByRole('menuitem', { name: 'Dashboard', exact: true }).click()
      await expect(certificateAction).toBeVisible()
      expect(
        await certificateAction.evaluate(
          (button) => getComputedStyle(button, '::after').animationName
        )
      ).toMatch(/^certificate-sheen/)
      expect((await certificateAction.boundingBox())!.width).toBeGreaterThanOrEqual(44)
      expect((await certificateAction.boundingBox())!.height).toBeGreaterThanOrEqual(44)
      expect((await certificateAction.locator('svg').boundingBox())!.width).toBeGreaterThanOrEqual(
        24
      )
      await expect(projectCard).toHaveAccessibleDescription('TC sertifikalı proje')
      await expect(projectCard.getByRole('button')).toHaveCount(0)
      await expect(certificateAction).toHaveText('')
      await page.screenshot({ path: testInfo.outputPath('certification-card.png') })
      await projectCard.press('Tab')
      await expect(certificateAction).toBeFocused()
      await expect(certificateAction).toHaveCSS('outline-width', '2px')
      await certificateAction.click()
      const preview = page.getByRole('dialog', { name: 'Tip sertifikası' })
      const renderedPage = preview.getByRole('img', { name: 'Tip sertifikası sayfa 1' })
      await expect(renderedPage).toBeVisible()
      await expect(page).toHaveURL(/\/app\/compdocs\/home$/)
      expect(
        await renderedPage.evaluate((surface: HTMLCanvasElement) => {
          const pixels = surface.getContext('2d')!.getImageData(0, 0, surface.width, 200).data
          return pixels.some((channel, index) => index % 4 === 0 && channel < 100)
        })
      ).toBe(true)
      await preview.screenshot({ path: testInfo.outputPath('certificate-preview.png') })
      const certificateDownload = page.waitForEvent('download')
      await preview.getByRole('button', { name: 'İndir', exact: true }).click()
      expect((await certificateDownload).suggestedFilename()).toBe('mmu-tc-certificate.pdf')
      await page.keyboard.press('Escape')
      await expect(preview).toBeHidden()
      await expect(certificateAction).toBeFocused()
      await projectCard.click()
      await expect(page.getByText('Total documents', { exact: true })).toBeVisible()
      await page.getByText('Executive Summary', { exact: true }).click()
      await expect(page.locator('.png-all')).toHaveCount(0)
      await expect(page.locator('.metrics .metric')).toHaveCount(5)
      await expect(page.locator('.summary')).toContainText('7 documents behind schedule')
      const scope = page.getByLabel('Panel or ATA', { exact: true })
      await scope.fill('Structures')
      await scope.press('Enter')
      await expect(page.locator('.metrics .metric').first()).toContainText('4')
      await page.locator('.scope').hover()
      await page.locator('.scope .n-base-clear').click()
      await expect(page.locator('.metrics .metric').first()).toContainText('7')
      await page.locator('.executive').getByRole('button', { name: 'Systems' }).click()
      await expect(page.locator('.metrics .metric').first()).toContainText('3')
      await page.locator('.executive').getByRole('button', { name: 'Systems' }).click()
      if (width === 1440 && theme === 'light') {
        await page.getByRole('button', { name: 'Generate Presentation' }).click()
        const download = page.waitForEvent('download')
        await page.getByRole('button', { name: 'Download PPTX' }).click()
        expect((await download).suggestedFilename()).toMatch(/\.pptx$/)
      }
      await page.getByText('Detailed Dashboard', { exact: true }).click()
      await expect(page.getByText('Overdue actions', { exact: true })).toHaveCount(0)
      expect(page.context().pages()).toHaveLength(1)
      await expect(page).toHaveURL(/\/app\/compdocs\/mmu\/dashboard$/)
      await expect(page.getByRole('button', { name: /^Tip sertifikasını önizle/ })).toHaveCount(0)
      await expect(preview).toBeHidden()
      const card = page.locator('.dashboard-grid + .panel-breakdown')
      const rows = card.locator('tbody tr')
      await expect(rows).toHaveCount(2)
      await expect(page.getByRole('button', { name: 'Refresh', exact: true })).toHaveCount(0)
      const reviewHeader = card.getByText('Airworthiness Review', { exact: true })
      await expect(reviewHeader).toBeVisible()
      const lineCount = await reviewHeader.evaluate((header) => {
        const range = document.createRange()
        range.selectNodeContents(header)
        return range.getClientRects().length
      })
      expect(lineCount).toBe(2)
      const distributions = page.locator('.dashboard-column .dashboard-card')
      await expect(distributions).toHaveCount(2)
      const labels = distributions.locator('.slice-label text')
      await expect(labels).toHaveCount(0)
      const chart = await distributions.first().locator('canvas').evaluateHandle(registeredChart)
      const radius = () =>
        chart.evaluate(
          (instance) =>
            (instance.getDatasetMeta(0).data[0] as import('chart.js').ArcElement).getProps(
              ['outerRadius'],
              true
            ).outerRadius
        )
      const originalRadius = await radius()
      const remaining = page.getByRole('group', { name: 'Remaining today' })
      await expect(remaining).toContainText('Actual 2')
      await expect(remaining).toContainText('Revised 0')
      const rightGap = await remaining.evaluate((node) => {
        return (
          node.parentElement!.getBoundingClientRect().right - node.getBoundingClientRect().right
        )
      })
      expect(Math.abs(rightGap)).toBeLessThan(2)
      await page.locator('.timeline-stack .chart-card').screenshot({
        path: testInfo.outputPath('burndown-summary.png'),
        animations: 'disabled'
      })
      await expect(page.getByText('TC · 28.07.2026', { exact: true })).toBeVisible()
      await expect(page.getByText('STC · 05.08.2026', { exact: true })).toBeVisible()
      await checkBurndownDetail(page, testInfo)
      await checkTodayPosition(page)
      expect(originalRadius).toBeGreaterThan(0)
      await page.getByRole('button', { name: 'Ayarlar', exact: true }).click()
      const toggle = page.getByRole('switch', { name: 'Pasta grafiklerde değerleri göster' })
      await expect(toggle).not.toBeChecked()
      await toggle.click()
      await page.getByRole('switch', { name: 'TC hedef tarihini göster', exact: true }).click()
      await page.getByRole('switch', { name: 'Bugün kalan dokümanları göster' }).click()
      await page.keyboard.press('Escape')
      // The settings dialog restores focus when its leave transition finishes.
      await expect(toggle).toBeHidden()
      await expect(page.getByRole('button', { name: 'Ayarlar', exact: true })).toBeFocused()
      await expect(labels).toHaveText(['7 (%100)', '7 (%100)'])
      if (width !== 1280) await checkDashboardDownloads(page, testInfo, theme, width)
      expect(await radius()).toBe(originalRadius)
      await chart.dispose()
      await page.reload()
      await expect(labels).toHaveText(['7 (%100)', '7 (%100)'])
      await expect(remaining).toHaveCount(0)
      await expect(page.getByText('TC · 28.07.2026', { exact: true })).toHaveCount(0)
      await expect(page.getByText('STC · 05.08.2026', { exact: true })).toBeVisible()
      const distributionLink = distributions.first().getByRole('link').first()
      await distributionLink.hover()
      await expect(distributionLink).toHaveCSS('text-decoration-line', 'none')
      const catCard = distributions.nth(1)
      await expect(catCard).toContainText('Document CAT')
      await expect(distributions.first().locator('.publication-group')).toHaveCount(2)
      await expect(distributions.first().locator('.publication-group').first()).toContainText(
        'Actual'
      )
      await expect(distributions.first().locator('.publication-group').last()).toContainText(
        'Not issued'
      )
      await expect(catCard.locator('.moc-distribution')).toContainText('Unspecified7100%')
      await expect(catCard.locator('.status-row')).toContainText('A7100%')
      await expect(distributions.first().locator('.status-row')).toHaveCount(1)
      await expect(catCard.locator('.status-row')).toHaveCount(1)
      await expect(catCard.locator('.moc-row')).toHaveCount(1)
      await expect(page.getByText('Accumulated pending days', { exact: true })).toHaveCount(0)
      await expect(page.getByText('Document release status', { exact: true })).toBeVisible()
      const bars = page.locator('.metric-card .n-progress')
      await expect(bars).toHaveCount(3)
      for (const bar of await bars.all()) {
        await expect(bar.locator('.n-progress-graph-line-fill')).toHaveCSS(
          'background-color',
          'rgb(146, 208, 80)'
        )
        await expect(bar.locator('.n-progress-graph-line-rail')).toHaveCSS(
          'background-color',
          'rgb(255, 0, 0)'
        )
      }
      await expect(page.getByText('12 days late', { exact: true })).toBeVisible()
      await expect(page.getByText('Revised plan · 10.07.2026', { exact: true })).toBeVisible()
      const categoryTabs = catCard.getByRole('tablist', { name: 'Document CAT' })
      await categoryTabs.getByRole('tab', { name: 'Actual' }).click()
      await expect(catCard.getByText('No CAT data')).toBeVisible()
      await expect(catCard.locator('.moc-distribution')).toHaveCount(0)
      await categoryTabs.getByRole('tab', { name: 'Not issued' }).press('Enter')
      await expect(catCard.getByRole('link', { name: 'A', exact: true })).toHaveAttribute(
        'href',
        /dashboard_delivery=remaining/
      )
      await categoryTabs.getByRole('tab', { name: 'All' }).click()
      await expect(page.locator('.risk-card, .quality-link')).toHaveCount(0)
      await page.getByText('Executive Summary', { exact: true }).click()
      await expect(page.locator('.dashboard-grid, .panel-breakdown')).toHaveCount(0)
      const riskCard = page.locator('.risk-card')
      await expect(riskCard.locator('.summary-item').nth(0)).toContainText('Very high1')
      await expect(riskCard.locator('.summary-item').nth(3)).toContainText('Low4')
      await expect(riskCard.getByText('Showing 1–2 of 4')).toBeVisible()
      await riskCard.getByRole('button', { name: 'Next page' }).press('Enter')
      await expect(riskCard.getByText('Showing 3–4 of 4')).toBeVisible()
      await riskCard.locator('.n-base-selection').click()
      await page.getByText('Very high risk', { exact: true }).click()
      await expect(page.locator('.n-base-select-menu:visible')).toHaveCount(0)
      await expect(riskCard.locator('.priority-header')).toHaveCount(1)
      await expect(riskCard.locator('.priority-header')).toContainText('Risk level 0')
      await page.screenshot({
        path: `test-results/risk-very-high-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await riskCard.locator('.n-base-selection').click()
      await page.getByText('All priorities', { exact: true }).last().click()
      await expect(riskCard.getByText('Showing 1–2 of 4')).toBeVisible()
      await riskCard.locator('.n-base-selection').click()
      await page.getByText('Medium risk', { exact: true }).click()
      await expect(riskCard.locator('.priority-header')).toHaveCount(1)
      await expect(riskCard.locator('.priority-header')).toContainText('Risk level 2')

      const health = (await page.locator('.executive').boundingBox())!
      const riskBox = (await riskCard.boundingBox())!
      expect(riskBox.y).toBeGreaterThanOrEqual(health.y + health.height)
      expect(riskBox.width).toBeCloseTo(health.width, 0)
      await page.getByText('Detailed Dashboard', { exact: true }).click()
      await expect(labels).toHaveText(['7 (%100)', '7 (%100)'])
      const cardBackground = await card.evaluate((node) => getComputedStyle(node).backgroundColor)
      await expect(catCard).toHaveCSS('background-color', cardBackground)
      await expect(distributions.first()).toHaveCSS('background-color', cardBackground)
      const statusBox = await distributions.first().boundingBox()
      const catBox = await catCard.boundingBox()
      const graphBox = await page.locator('.dashboard-grid').boundingBox()
      const burndownBox = await page
        .locator('.dashboard-grid .chart-card')
        .filter({ hasText: 'Schedule and delivery burndown' })
        .boundingBox()
      const flowBox = await page.locator('.dashboard-grid .metric-card').boundingBox()
      expect(catBox!.y).toBeGreaterThanOrEqual(statusBox!.y + statusBox!.height)
      if (width === 390) {
        expect(burndownBox!.y).toBeGreaterThanOrEqual(catBox!.y + catBox!.height)
        expect(burndownBox!.width).toBeCloseTo(graphBox!.width, 0)
      } else {
        expect(burndownBox!.y).toBeCloseTo(statusBox!.y, 0)
        expect(burndownBox!.x).toBeGreaterThan(statusBox!.x + statusBox!.width)
      }
      expect(flowBox!.y).toBeGreaterThanOrEqual(burndownBox!.y + burndownBox!.height)
      expect(flowBox!.x).toBeCloseTo(burndownBox!.x, 0)
      if (width !== 390)
        expect(flowBox!.y + flowBox!.height).toBeCloseTo(catBox!.y + catBox!.height, 0)
      if (width === 1280) {
        const grid = page.locator('.dashboard-grid')
        await grid.evaluate((element) => {
          element.parentElement!.style.maxWidth = '900px'
        })
        await expect
          .poll(async () => {
            const status = (await distributions.first().boundingBox())!
            const burndown = (await page.locator('.timeline-stack .chart-card').boundingBox())!
            return burndown.y > status.y
          })
          .toBe(true)
        await grid.evaluate((element) => {
          element.parentElement!.style.removeProperty('max-width')
        })
      }
      await expect(card).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(24, 24, 28)' : 'rgb(255, 255, 255)'
      )
      const tabs = card.getByRole('tablist', { name: 'Panel breakdown mode' })
      const tabsBox = await tabs.boundingBox()
      const tableBox = await card.locator('.n-data-table').boundingBox()
      expect(tabsBox!.y + tabsBox!.height).toBeLessThanOrEqual(tableBox!.y)
      const panelTab = tabs.getByRole('tab', { name: 'Document Name' })
      expect(await tabs.getByRole('tab').allTextContents()).toEqual([
        'Document Name',
        'Cover Page Number',
        'ATA based'
      ])
      await expect(panelTab).toHaveAttribute('aria-selected', 'true')
      await expect(panelTab).toHaveClass(/n-tabs-tab--active/)
      await expect(panelTab).toHaveCSS(
        'color',
        theme === 'dark' ? 'rgb(99, 226, 183)' : 'rgb(24, 160, 88)'
      )
      await expect(rows).toHaveCount(2)
      const timeline = page.locator('.timeline-surface canvas')
      await timeline.scrollIntoViewIfNeeded()
      const chartHandle = await timeline.evaluateHandle(registeredChart)
      const todayOffset = await chartHandle.evaluate((chart) => {
        const marker = chart.options.plugins?.annotation?.annotations as Record<
          string,
          { xMin: number }
        >
        const end = chart.getDatasetMeta(1).data.at(-1)!
        return chart.scales.x.getPixelForValue(marker.today.xMin) - end.getProps(['x'], true).x
      })
      expect(Math.abs(todayOffset)).toBeLessThan(1)
      const hoverPoint = await chartHandle.evaluate((chart) => {
        const x = chart.scales.x.getPixelForValue(new Date(2026, 6, 5).getTime())
        return { x, y: (chart.chartArea.top + chart.chartArea.bottom) / 2 }
      })
      await timeline.hover({ position: hoverPoint })
      await expect
        .poll(() =>
          chartHandle.evaluate((chart) =>
            chart.tooltip?.dataPoints?.map((item) => ({
              label: item.dataset.label,
              value: item.parsed.y
            }))
          )
        )
        .toEqual([
          { label: 'Planned', value: 0 },
          { label: 'Actual', value: 7 },
          { label: 'Revised plan', value: 7 }
        ])
      await expect.poll(() => chartHandle.evaluate((chart) => chart.tooltip?.opacity)).toBe(1)
      await page.screenshot({ path: `test-results/burndown-${theme}-${width}.png` })
      await expect(rows.first()).toContainText('27, 28')
      await rows.first().dblclick()
      await expect(rows.first()).toHaveAttribute('aria-selected', 'true')
      await expect(page.locator('.scope')).toContainText('Systems')
      await expect(page.getByText('12 days late', { exact: true })).toHaveCount(0)
      // The revised-plan comparison disappears on this scope change. Check the
      // rendered line immediately, before an incorrect transition could settle.
      const offsets = await chartHandle.evaluate((chart) => {
        const ChartJS = chart.constructor as typeof import('chart.js').Chart
        const annotation = ChartJS.registry.getPlugin(
          'annotation'
        ) as typeof import('chartjs-plugin-annotation').default
        const marker = annotation.getAnnotations(chart).find((item) => item.options.id === 'today')!
        const end = chart.getDatasetMeta(1).data.at(-1)!.getProps(['x'], true).x
        return [marker.x, marker.x2, marker.label!.centerX].map((x) => Math.abs(x - end))
      })
      expect(Math.max(...offsets)).toBeLessThan(1)
      await chartHandle.dispose()
      await expect(page.locator('.metrics .metric').first()).toContainText('3')
      await expect(catCard.locator('.status-row')).toContainText('A3100%')
      await expect(labels).toHaveText(['3 (%100)', '3 (%100)'])
      await expect(catCard.locator('.moc-distribution')).toContainText('Unspecified3100%')
      if (width === 1280) {
        await checkDashboardDownloads(page, testInfo, theme, width)
        await expect(rows.first()).toHaveAttribute('aria-selected', 'true')
        await expect(labels).toHaveText(['3 (%100)', '3 (%100)'])
      }
      await rows.first().dblclick()
      await expect(page.locator('.metrics .metric').first()).toContainText('7')
      await rows.first().focus()
      await rows.first().press('Enter')
      await expect(page.locator('.metrics .metric').first()).toContainText('3')
      await expect(rows.first().locator('td').last()).toHaveText('3')
      const dimensions = await page.evaluate(() => ({
        width: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth
      }))
      expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
      await page.screenshot({ path: `test-results/panel-${theme}-${width}.png`, fullPage: true })
      await catCard.scrollIntoViewIfNeeded()
      await page.screenshot({ path: `test-results/cat-${theme}-${width}.png` })
      await page.getByText('Executive Summary', { exact: true }).click()
      await expect(page.locator('.metrics .metric').first()).toContainText('3')
      await page.locator('.risk-card').scrollIntoViewIfNeeded()
      await page.screenshot({ path: `test-results/risk-${theme}-${width}.png` })
      await page.getByText('Detailed Dashboard', { exact: true }).click()
      await tabs.getByRole('tab', { name: 'Cover Page Number' }).click()
      await expect(rows).toHaveCount(2)
      await expect(rows.first().locator('td').last()).toHaveText('2')
      await rows.first().press('Enter')
      await expect(page.locator('.scope')).toContainText('Systems')
      await expect(page.locator('.metrics .metric').first()).toContainText('3')
      await expect(catCard.getByRole('link', { name: 'A', exact: true })).toHaveAttribute(
        'href',
        /dashboard_panel=Systems/
      )
      await tabs.getByRole('tab', { name: 'ATA based' }).click()
      await expect(rows).toHaveCount(3)
      await expect(page.locator('.metrics .metric').first()).toContainText('7')
      await rows.first().dblclick()
      await expect(page.locator('.scope')).toContainText('Systems · ATA 27')

      const statusCanvas = distributions.first().locator('canvas')
      await statusCanvas.scrollIntoViewIfNeeded()
      const { width: chartWidth, height: chartHeight } = (await statusCanvas.boundingBox())!
      await statusCanvas.click({ position: { x: chartWidth / 2, y: chartHeight / 2 } })
      await expect(page).toHaveURL(/\/app\/compdocs\/mmu\/dashboard$/)
      const arc = {
        x: chartWidth / 2,
        y: chartHeight / 2 - Math.min(chartWidth, chartHeight) * 0.4
      }
      await statusCanvas.hover({ position: arc })
      await expect(statusCanvas).toHaveCSS('cursor', 'pointer')
      await statusCanvas.click({ position: arc })
      await expect(page).toHaveURL(/\/app\/compdocs\/mmu\?/)
      const deliveryFilter = page.getByText('Not issued · Delayed · Systems · ATA 27', {
        exact: true
      })
      await expect(deliveryFilter).toBeVisible()
      await expect.poll(() => listQueries.at(-1)?.get('dashboard_delivery')).toBe('delayed')
      expect(listQueries[0].get('dashboard_panel_id')).toBe('21')
      expect(listQueries[0].get('dashboard_ata')).toBe('27')
      expect(listQueries[0].get('page')).toBe('1')

      const requestsBeforeReload = listQueries.length
      await page.reload()
      await expect(deliveryFilter).toBeVisible()
      await expect.poll(() => listQueries.length).toBeGreaterThan(requestsBeforeReload)
      expect(listQueries[requestsBeforeReload].get('dashboard_delivery')).toBe('delayed')
      await page.goBack()
      await expect(page).toHaveURL(/\/app\/compdocs\/mmu\/dashboard$/)
      await expect(tabs.getByRole('tab', { name: 'ATA based' })).toHaveAttribute(
        'aria-selected',
        'true'
      )
      await expect(rows).toHaveCount(3)
      await expect(rows.first()).toHaveAttribute('aria-selected', 'true')
      const catLink = catCard.getByRole('link', { name: 'Unspecified', exact: true })
      await catLink.focus()
      await catLink.press('Enter')
      await expect(
        page.getByText('CAT unspecified · Systems · ATA 27', { exact: true })
      ).toBeVisible()
      await expect.poll(() => listQueries.at(-1)?.get('dashboard_cat')).toBe('')
      expect(listQueries.at(-1)?.get('dashboard_panel_id')).toBe('21')
      await page.getByRole('button', { name: 'Clear dashboard filter' }).click()
      await expect(page).toHaveURL(/\/app\/compdocs\/mmu$/)
      await expect.poll(() => listQueries.at(-1)?.has('dashboard_cat')).toBe(false)
      expect(listQueries.at(-1)?.has('dashboard_panel_id')).toBe(false)
      await expect(page.getByRole('button', { name: 'TC / STC', exact: true })).toHaveCount(0)

      targets.stc_date = '2028-08-05'
      await checkMonthlyIntervals(page, testInfo)
    })
  }
}

async function checkTodayPosition(page: Page) {
  await page.getByRole('button', { name: 'Expand burndown chart' }).click()
  const modal = page.locator('.burndown-modal')
  const detail = await modal.locator('canvas').evaluateHandle(registeredChart)
  const zoom = modal.getByRole('button', { name: 'Zoom in' })
  const plot = modal.locator('.detail-scroll')
  const position = () =>
    detail.evaluate((chart) => {
      const ChartJS = chart.constructor as typeof import('chart.js').Chart
      const plugin = ChartJS.registry.getPlugin(
        'annotation'
      ) as typeof import('chartjs-plugin-annotation').default
      const marker = plugin.getAnnotations(chart).find((item) => item.options.id === 'today')!
      const axis = chart.scales.x
      const expected = axis.getPixelForValue(new Date(2026, 6, 22).getTime())
      if (expected < axis.left || expected > axis.right) return 'outside'
      const actual = chart.getDatasetMeta(1).data.at(-1)!.getProps(['x'], true).x
      return Math.max(
        ...[marker.x, marker.x2, marker.label!.centerX, actual].map((x) => Math.abs(x - expected))
      )
    })
  await expect.poll(position).toBeLessThan(1)
  for (let i = 0; i < 3; i++) await zoom.click()
  await expect.poll(position).toBe('outside')
  await plot.press('ArrowRight')
  for (let i = 0; i < 3; i++) await zoom.click()
  await expect(modal.locator('.date-range')).toHaveText('22.07.2026 – 23.07.2026')
  await expect.poll(position).toBeLessThan(1)
  await plot.press('ArrowLeft')
  await expect(modal.locator('.date-range')).toHaveText('21.07.2026 – 22.07.2026')
  await expect.poll(position).toBeLessThan(1)
  await plot.press('ArrowLeft')
  await expect.poll(position).toBe('outside')
  await modal.getByRole('button', { name: 'Reset zoom' }).click()
  await expect.poll(position).toBeLessThan(1)
  await detail.dispose()
  await page.keyboard.press('Escape')
  await expect(modal).toBeHidden()
}

async function checkMonthlyIntervals(page: Page, testInfo: TestInfo) {
  await page.goto('/app/compdocs/mmu/dashboard')
  await expect(page.getByText('STC · 05.08.2028')).toBeVisible()
  const longChart = await page.locator('.timeline-surface canvas').evaluateHandle(registeredChart)
  await page.getByRole('button', { name: 'Ayarlar', exact: true }).click()
  for (const step of [1, 3, 6, 2, 12, 1]) {
    await page.locator('[aria-labelledby="timeline-interval"]').click()
    await page.getByText(step + ' ay', { exact: true }).click()
    await expect
      .poll(() => longChart.evaluate((chart) => chart.scales.x.ticks.map((tick) => tick.label)))
      .toEqual(
        Array.from({ length: Math.floor(25 / step) + 1 }, (_, index) => {
          const month = 6 + index * step
          return (
            '01.' +
            String(1 + (month % 12)).padStart(2, '0') +
            '.' +
            (2026 + Math.floor(month / 12))
          )
        })
      )
  }
  await page.keyboard.press('Escape')
  await expect(page.getByText('Burndown tarih aralığı')).toBeHidden()
  await page.locator('.burndown-card').screenshot({ path: testInfo.outputPath('monthly.png') })
  await longChart.dispose()
  await page.getByRole('button', { name: 'Expand burndown chart' }).click()
  const modal = page.locator('.burndown-modal')
  const detail = await modal.locator('canvas').evaluateHandle(registeredChart)
  const count = () => detail.evaluate((chart) => chart.scales.x.ticks.length)
  await expect.poll(count).toBe(26)
  await modal.getByRole('button', { name: 'Zoom in' }).click()
  await expect.poll(count).toBeLessThan(26)
  await expect.poll(count).toBeGreaterThan(10)
  for (let i = 0; i < 5; i++) await modal.getByRole('button', { name: 'Zoom in' }).click()
  await expect.poll(count).toBeLessThanOrEqual(2)
  await expect.poll(count).toBeGreaterThan(0)
  await modal.getByRole('button', { name: 'Reset zoom' }).click()
  await expect.poll(count).toBe(26)
  await page.keyboard.press('Escape')
  await detail.dispose()
}

// Use the loaded Chart.js module's public registry in the production artifact.
async function registeredChart(canvas: HTMLElement | SVGElement) {
  const moduleUrls = performance
    .getEntriesByType('resource')
    .map((resource) => new URL(resource.name))
    .filter(
      (url) => url.origin === location.origin && /^\/core\/assets\/[^/]+\.js$/.test(url.pathname)
    )
  for (const url of moduleUrls) {
    const chartModule: Record<string, unknown> = await import(url.href)
    const ChartJS = Object.values(chartModule).find(
      (value): value is typeof import('chart.js').Chart =>
        typeof value === 'function' && 'getChart' in value && typeof value.getChart === 'function'
    )
    const chart = ChartJS?.getChart(canvas as HTMLCanvasElement)
    if (chart) return chart
  }
  throw new Error('The chart was not registered in any loaded module')
}

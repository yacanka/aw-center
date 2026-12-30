import { test, expect } from '@playwright/test'
import { pathToFileURL } from 'node:url'
import { readFileSync, writeFileSync } from 'node:fs'

for (const width of [1440, 390]) {
  test('offline dashboard at ' + width + 'px', async ({ page, context }, testInfo) => {
    // Exercise the release artifact without a live Django server. The backend tests
    // check authorization, projection and both escaping contexts on the actual response.
    const template = readFileSync('dist/certification-dashboard.template.html', 'utf8')
    const data = readFileSync('tests/fixtures/dashboardHtml.json', 'utf8')
    const html = template.replace('__AW_DASHBOARD_SNAPSHOT_V1__', () =>
      data
        .replaceAll('<', '\\u003c')
        .replaceAll('&', '&amp;')
        .replaceAll('"', '&quot;')
        .replaceAll('>', '&gt;')
    )
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    page.on('request', (request) => {
      if (/^https?:/.test(request.url())) errors.push('Unexpected network request')
    })
    await context.setOffline(true)
    await page.setViewportSize({ width, height: 900 })
    await page.emulateMedia({ colorScheme: width === 390 ? 'dark' : 'light' })
    if (width === 390) {
      const macro = html.slice(html.indexOf('<iframe'), html.indexOf('</body>'))
      // Navigate to real host markup instead of sending a megabyte through page.evaluate.
      const host = testInfo.outputPath('macro-host.html')
      writeFileSync(
        host,
        '<style>body{margin:0}button{display:none}</style><div id="host">Confluence</div>' + macro
      )
      await page.goto(pathToFileURL(host).href)
      await expect(page.locator('#host')).toHaveText('Confluence')
    } else {
      const file = testInfo.outputPath('dashboard.html')
      writeFileSync(file, html)
      await page.goto(pathToFileURL(file).href)
    }
    const app = page.frameLocator('iframe')
    const group = app.getByRole('button', { name: 'Other Projects' })
    const standalone = app.getByRole('link', { name: 'Aviation Demo' })
    await expect(standalone.locator('img')).toHaveJSProperty('naturalWidth', 1)
    await expect(group.locator('img')).toHaveJSProperty('naturalWidth', 3)
    await group.click()
    const options = app.getByRole('dialog')
    await expect(
      options.getByRole('link', { name: 'Empty Project' }).locator('img')
    ).toHaveJSProperty('naturalWidth', 1)
    await expect(options.getByRole('link', { name: /Example/ }).locator('img')).toHaveJSProperty(
      'naturalWidth',
      3
    )
    await expect(app.getByText('Example </script>', { exact: false })).toBeVisible()
    expect(await app.locator('body').evaluate(() => Reflect.has(window, 'injected'))).toBe(false)
    await expect(app.getByText('Güncellendi 30.11.2026 01:30:00')).toBeVisible()
    await app.getByText('Empty Project', { exact: true }).click()
    await expect(app.locator('.summary .metric strong').first()).toHaveText('0')
    await app.getByRole('link', { name: 'Proje seçimi' }).click()
    await app.getByRole('link', { name: 'Aviation Demo' }).click()
    await expect(app.locator('.summary .metric strong')).toHaveText(['6', '2', '0', '4', '4'])
    await expect(app.locator('canvas')).toHaveCount(3)
    await expect(app.getByText('TC · 18.11.2026')).toBeVisible()
    await expect(app.locator('a:not(:has-text("Proje seçimi"))')).toHaveCount(0)
    await expect(app.getByText(/risk|executive summary|proje dokümanları/i)).toHaveCount(0)
    await app.getByRole('tab', { name: 'Actual', exact: true }).first().click()
    await expect(app.getByText('Not issued by MoC')).toHaveCount(0)
    await app.getByRole('tab', { name: 'All', exact: true }).first().click()
    await app.getByText('Flight Controls', { exact: true }).first().dblclick()
    await expect(app.locator('.summary .metric strong')).toHaveText(['3', '1', '0', '2', '2'])
    await app.getByText('Cover Page Number', { exact: true }).first().click()
    await expect(app.locator('.summary .metric strong').first()).toHaveText('6')
    await app.getByText('ATA based', { exact: true }).first().click()
    await app.locator('tr[aria-label*="27-00"]').press('Enter')
    await expect(app.locator('.summary .metric strong').first()).toHaveText('3')
    await app.getByRole('button', { name: 'Ayarlar' }).click()
    await app.getByRole('switch').first().click()
    await page.keyboard.press('Escape')
    await expect(app.locator('.slice-labels').first()).toBeVisible()
    await app.getByRole('button', { name: 'Burndown grafiğini büyüt' }).click()
    await expect(app.locator('.burndown-modal')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(app.locator('.burndown-modal')).toHaveCount(0)
    expect(
      await app.locator('body').evaluate(() => document.documentElement.scrollWidth <= innerWidth)
    ).toBe(true)
    if (width === 1440) {
      await expect(app.locator('.timeline-surface')).toHaveCSS('overflow-x', 'auto')
      // The off-screen export is mounted only while the PNG is being prepared.
      await app.locator('body').evaluate((body) => {
        const observer = new MutationObserver(() => {
          const plot = body.querySelector('.png-surface .timeline-surface')
          if (!plot) return
          observer.disconnect()
          const style = getComputedStyle(plot)
          body.dataset.exportOverflow = [style.overflowX, style.overflowY].join(' ')
        })
        observer.observe(body, { childList: true, subtree: true })
      })
      await app.getByRole('button', { name: 'Tüm grafikleri indir (PNG)' }).click()
      const download = page.waitForEvent('download', { timeout: 12000 })
      await app.getByRole('button', { name: /PNG indir/ }).click()
      const result = await download
      expect(result.suggestedFilename()).toBe('dashboard-charts.png')
      expect(readFileSync(await result.path()).readUInt32BE(16)).toBe(3720)
      expect(await app.locator('body').getAttribute('data-export-overflow')).toBe('hidden hidden')
    }
    expect(errors).toEqual([])
  })
}

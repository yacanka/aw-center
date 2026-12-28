import { expect, type Page, type TestInfo } from '@playwright/test'
import JSZip from 'jszip'
import { readFile } from 'node:fs/promises'

const charts = [
  ['Document CAT', 'document-cat'],
  ['Document status', 'document-status'],
  ['Schedule and delivery burndown', 'schedule-and-delivery-burndown'],
  ['Document release status', 'document-release-status']
] as const

export async function checkDashboardDownloads(
  page: Page,
  testInfo: TestInfo,
  theme: 'light' | 'dark',
  width: number
) {
  const grid = page.locator('.dashboard-grid')
  await expect(grid.getByRole('button', { name: /kartını PNG olarak indir/ })).toHaveCount(4)
  if (width !== 390) {
    const cat = (await grid.locator('.dashboard-card').last().boundingBox())!
    const release = (await grid.locator('.metric-card').boundingBox())!
    expect(release.y + release.height).toBeCloseTo(cat.y + cat.height, 0)
  }
  await grid.locator('.png-all').click()
  const [archive] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'ZIP indir · 3×' }).click()
  ])
  expect(archive.suggestedFilename()).toBe('dashboard-charts.zip')
  const zip = await JSZip.loadAsync(await readFile(await archive.path()), { checkCRC32: true })
  expect(Object.keys(zip.files).sort()).toEqual(charts.map(([, file]) => file + '.png').sort())
  for (const [, file] of charts) {
    const bytes = await zip.file(file + '.png')!.async('nodebuffer')
    expect(bytes.subarray(1, 4).toString()).toBe('PNG')
    expect(bytes.readUInt32BE(16)).toBeGreaterThan(0)
    expect(bytes.readUInt32BE(20)).toBeGreaterThan(0)
  }
  const initialTheme = await page.locator('html').getAttribute('data-theme')
  const first = grid.getByRole('button', { name: /kartını PNG olarak indir/ }).first()
  await first.press('Enter')
  await expect(page.getByRole('switch', { name: 'Şeffaf arka plan' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(first).toBeFocused()
  const opposite = width === 1440
  const transparent = width !== 1280
  const dark = opposite ? theme === 'light' : theme === 'dark'
  for (const [title, file] of charts) {
    const button = grid.getByRole('button', { name: title + ' kartını PNG olarak indir' })
    const card = grid
      .locator('.n-card')
      .filter({ has: page.getByRole('button', { name: title + ' kartını PNG olarak indir' }) })
    const rect = (await card.boundingBox())!
    await button.press('Enter')
    const dialog = page.getByRole('dialog').filter({ hasText: title + ' · PNG indir' })
    await expect(dialog).toBeVisible()
    if (opposite) await dialog.getByText(dark ? 'Koyu' : 'Açık', { exact: true }).click()
    const toggle = dialog.getByRole('switch', { name: 'Şeffaf arka plan' })
    await expect(toggle).toBeChecked()
    if (!transparent) await toggle.click()
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 5000 }),
      dialog.getByRole('button', { name: 'PNG indir · 3×' }).click()
    ])
    expect(download.suggestedFilename()).toBe(file + '.png')
    const path = testInfo.outputPath(file + '.png')
    await download.saveAs(path)
    const bytes = await readFile(path)
    expect(bytes.subarray(1, 4).toString()).toBe('PNG')
    const result = await page.evaluate(async (data) => {
      const img = new Image()
      img.src = 'data:image/png;base64,' + data
      await img.decode()
      const canvas = document.createElement('canvas')
      canvas.width = img.width
      canvas.height = img.height
      const ctx = canvas.getContext('2d')!
      ctx.drawImage(img, 0, 0)
      const bg = ctx.getImageData(24, 24, 1, 1).data
      const pixels = ctx.getImageData(0, 0, img.width, img.height).data
      let ink = 0
      let titleTone = 0
      for (let i = 0; i < pixels.length; i += 16) {
        if (pixels[i + 3] > 200 && (bg[3] === 0 || Math.abs(pixels[i] - bg[0]) > 45)) {
          ink++
          if (i < img.width * 4 * 160 && i % (img.width * 4) < img.width * 2)
            titleTone = Math.max(titleTone, pixels[i])
        }
      }
      return {
        width: img.width,
        height: img.height,
        alpha: bg[3],
        background: bg[0],
        ink,
        titleTone
      }
    }, bytes.toString('base64'))
    expect(Math.abs(result.width - rect.width * 3)).toBeLessThan(3)
    expect(Math.abs(result.height - rect.height * 3)).toBeLessThan(4)
    expect(result.alpha).toBe(transparent ? 0 : 255)
    if (!transparent) expect(result.background < 128).toBe(dark)
    expect(result.ink).toBeGreaterThan(500)
    if (transparent) expect(result.titleTone > 165).toBe(dark)
    await expect(dialog).toBeHidden()
    await expect(button).toBeFocused()
    await expect(page.locator('html')).toHaveAttribute('data-theme', initialTheme!)
    await expect(page.locator('.png-surface')).toHaveCount(0)
  }
}

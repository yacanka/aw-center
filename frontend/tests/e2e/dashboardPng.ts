import { expect, type Page, type TestInfo } from '@playwright/test'
import { readFile } from 'node:fs/promises'

export async function checkDashboardDownloads(
  page: Page,
  testInfo: TestInfo,
  theme: 'light' | 'dark',
  width: number
) {
  const grid = page.locator('.dashboard-grid')
  await expect(grid.locator('.n-card')).toHaveCount(4)
  await expect(grid.getByRole('button', { name: /kartını PNG olarak indir/ })).toHaveCount(0)
  if (width !== 390) {
    const cat = (await grid.locator('.dashboard-card').last().boundingBox())!
    const release = (await grid.locator('.metric-card').boundingBox())!
    expect(release.y + release.height).toBeCloseTo(cat.y + cat.height, 0)
  }
  const initialTheme = await page.locator('html').getAttribute('data-theme')
  const button = page.locator('.dashboard-toolbar').getByRole('button', {
    name: /^(Download all charts|Tüm grafikleri indir) \(PNG\)$/
  })
  await expect(button).toHaveText('')
  await expect(button.locator('svg')).toBeVisible()
  await button.press('Enter')
  await expect(page.getByRole('switch', { name: 'Şeffaf arka plan' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(button).toBeFocused()
  const opposite = width === 1440
  const transparent = width !== 1280
  const dark = opposite ? theme === 'light' : theme === 'dark'
  await button.press('Enter')
  const dialog = page.getByRole('dialog').filter({ hasText: 'PNG' })
  await expect(dialog).toBeVisible()
  if (opposite) await dialog.getByText(dark ? 'Koyu' : 'Açık', { exact: true }).click()
  const toggle = dialog.getByRole('switch', { name: 'Şeffaf arka plan' })
  await expect(toggle).toBeChecked()
  if (!transparent) await toggle.click()
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 10000 }),
    dialog.getByRole('button', { name: 'PNG indir · 3×' }).click()
  ])
  expect(download.suggestedFilename()).toBe('dashboard-charts.png')
  const path = testInfo.outputPath('dashboard-charts.png')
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
    const bg = ctx.getImageData(36, 36, 1, 1).data
    const pixels = ctx.getImageData(0, 0, img.width, img.height).data
    const ink = [0, 0, 0, 0]
    let titleTone = 0
    for (let y = 0; y < img.height; y += 2) {
      for (let x = 0; x < img.width; x += 2) {
        const i = (y * img.width + x) * 4
        if (pixels[i + 3] > 200 && (bg[3] === 0 || Math.abs(pixels[i] - bg[0]) > 45)) {
          const right = x > img.width * 0.54
          const lower = y > img.height * (right ? 0.74 : 0.5)
          ink[Number(right) + Number(lower) * 2]++
          if (y < 160 && x < img.width / 2) titleTone = Math.max(titleTone, pixels[i])
        }
      }
    }
    return { width: img.width, height: img.height, alpha: bg[3], background: bg[0], ink, titleTone }
  }, bytes.toString('base64'))
  expect(result.width).toBe(1240 * 3)
  expect(result.height).toBeGreaterThan(2000)
  expect(result.alpha).toBe(transparent ? 0 : 255)
  if (!transparent) expect(result.background < 128).toBe(dark)
  for (const pixels of result.ink) expect(pixels).toBeGreaterThan(500)
  if (transparent) expect(result.titleTone > 165).toBe(dark)
  await expect(dialog).toBeHidden()
  await expect(button).toBeFocused()
  await expect(page.locator('html')).toHaveAttribute('data-theme', initialTheme!)
  await expect(page.locator('.png-surface')).toHaveCount(0)
}

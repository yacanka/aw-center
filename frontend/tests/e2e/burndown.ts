import { expect, type Page, type TestInfo } from '@playwright/test'

export async function checkBurndownDetail(page: Page, info: TestInfo) {
  const open = page.getByRole('button', { name: /Expand burndown chart|Burndown grafiğini büyüt/ })
  await open.press('Enter')
  const modal = page.locator('.burndown-modal')
  const range = modal.locator('.date-range')
  await expect(modal.locator('canvas')).toBeVisible()
  const full = await range.innerText()
  const reset = modal.getByRole('button', { name: /Reset zoom|Sıfırla/ })
  await expect(reset).toHaveText('')
  await expect(reset.locator('svg')).toBeVisible()
  await expect(
    modal.getByRole('button', {
      name: /Earlier dates|Later dates|Önceki tarihler|Sonraki tarihler/
    })
  ).toHaveCount(0)
  await expect(reset).toBeDisabled()
  await modal.getByRole('button', { name: /Zoom in|Yakınlaştır/ }).click()
  await expect(range).not.toHaveText(full)
  const zoomed = await range.innerText()
  const plot = modal.locator('.detail-scroll')
  const box = (await plot.boundingBox())!
  const mid = box.y + box.height / 2
  await page.mouse.move(box.x + box.width * 0.4, mid)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.75, mid, { steps: 5 })
  await page.mouse.up()
  await expect(range).not.toHaveText(zoomed)
  const earlier = await range.innerText()
  await page.mouse.move(box.x + box.width * 0.4, mid)
  await expect(range).toHaveText(earlier)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.2, mid, { steps: 3 })
  await page.mouse.up()
  await expect(range).not.toHaveText(earlier)
  await modal.screenshot({ path: info.outputPath('burndown-detail.png'), animations: 'disabled' })
  await reset.click()
  await expect(range).toHaveText(full)
  await modal.locator('canvas').hover()
  await page.mouse.wheel(0, -100)
  await expect(range).not.toHaveText(full)
  await page.keyboard.press('Escape')
  await expect(modal).toBeHidden()
  await expect(open).toBeFocused()
}

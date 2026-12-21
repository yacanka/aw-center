import { chromium } from '@playwright/test'
import { join } from 'node:path'
const [origin, directory, channel] = process.argv.slice(2)
const browser = await chromium.launch(channel ? { channel } : {})
try {
  const page = await browser.newPage()
  page.setDefaultTimeout(60000)
  await page.goto(origin + '/app/login')
  await page
    .getByPlaceholder('Enter your registration number')
    .fill(process.env.DJANGO_SUPERUSER_USERNAME)
  await page.getByPlaceholder('Enter your password').fill(process.env.DJANGO_SUPERUSER_PASSWORD)
  await page.getByRole('button', { name: 'Login', exact: true }).click()
  await page.waitForURL('**/app/home')
  await page.goto(origin + '/app/compare')
  const uploads = page.locator('input[type=file]')
  await uploads.nth(0).setInputFiles(join(directory, 'old.xlsx'))
  await uploads.nth(1).setInputFiles(join(directory, 'new.xlsx'))
  await page.getByRole('button', { name: 'Inspect tables', exact: true }).click()
  const download = page.waitForEvent('download', { timeout: 90000 })
  await page.getByRole('button', { name: 'Compare and download' }).click()
  await (await download).saveAs(join(directory, 'download.xlsx'))
} finally {
  await browser.close()
}

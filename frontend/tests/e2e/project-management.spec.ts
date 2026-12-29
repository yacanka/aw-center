import { projectImageBase64, projectImageKey } from '../fixtures/projectArtwork'
import { expect, test, type Page } from '@playwright/test'

async function openProjects(
  page: Page,
  admin: boolean,
  theme: string,
  items: Record<string, unknown>[] = []
) {
  let project: Record<string, unknown> | undefined
  let confirmation = ''
  await page.route('**/api/**', (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    let json: unknown = { count: 0, results: [] }
    if (path === '/api/session/')
      json = {
        state: 'authenticated',
        user: { id: 1, username: 'tester', is_staff: admin, is_superuser: admin, is_active: true }
      }
    else if (path === '/api/users/preferences/') json = { theme, has_particles: false }
    else if (path === '/api/projects/' || path === '/api/projects/overview/') json = []
    else if (path === '/api/projects/management/artwork/') {
      json = request.method() === 'POST' ? { key: projectImageKey, label: 'My aircraft' } : []
    } else if (path === `/api/projects/management/artwork/${projectImageKey}/`) {
      return route.fulfill({
        body: Buffer.from(projectImageBase64, 'base64'),
        contentType: 'image/webp'
      })
    } else if (path === '/api/projects/management/order/') {
      expect(request.postDataJSON()).toEqual([
        { slug: 'second', version: 2 },
        { slug: 'first', version: 1 }
      ])
      items.reverse()
      return route.fulfill({ status: 204 })
    } else if (path === '/api/projects/management/') {
      if (request.method() === 'POST') {
        project = { ...request.postDataJSON(), version: 1, has_tc_certificate: false }
        json = project
      } else json = project ? [project] : items
    } else if (path === '/api/projects/export/') {
      json = { schema_version: 1, projects: project ? [project] : items }
    } else if (path === '/api/projects/imports/preview/') {
      json = {
        confirmation_token: 'preview',
        rows: [
          {
            slug: 'first',
            status: 'new',
            changes: { name: { before: null, after: 'First project' } },
            errors: []
          },
          {
            slug: 'second',
            status: 'changed',
            changes: { name: { before: 'Old', after: 'New' } },
            errors: []
          },
          { slug: 'third', status: 'error', changes: {}, errors: ['Invalid code'] }
        ]
      }
    } else if (path === '/api/projects/imports/confirm/') {
      confirmation = request.postDataBuffer()!.toString()
      json = { created: 1, updated: 0, skipped: 1, errors: 1 }
    } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    return route.fulfill({ json })
  })
  await page.goto('/app/projects')
  return { confirmation: () => confirmation, project: () => project }
}

for (const [width, theme] of [
  [1440, 'light'],
  [390, 'dark']
] as const) {
  test('Superuser manages an empty catalog in ' + theme + ' mode at ' + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const api = await openProjects(page, true, theme)
    await expect(page.getByText(/Henüz proje yok/)).toBeVisible()
    const importButton = page.getByRole('button', { name: 'Dosyadan içe aktar' })
    const exportButton = page.getByRole('button', { name: 'Tümünü dışa aktar' })
    const refreshButton = page.getByRole('button', { name: 'Yenile', exact: true })
    for (const button of [importButton, exportButton, refreshButton]) {
      await expect(button).toHaveText('')
      await expect(button.locator('svg:not(.n-base-loading__icon)')).toBeVisible()
    }
    await refreshButton.focus()
    await expect(page.getByText('Yenile', { exact: true })).toBeVisible()
    await Promise.all([
      page.waitForResponse('**/api/projects/management/'),
      page.waitForResponse('**/api/projects/'),
      refreshButton.press('Enter')
    ])
    await expect(refreshButton).toHaveAttribute('aria-busy', 'false')
    await expect(exportButton).toBeDisabled()
    await page.getByRole('button', { name: 'Yeni proje' }).click()
    const form = page.locator('.n-drawer-content')
    await form.locator('input').first().fill('New project')
    await expect(form.locator('input').nth(1)).toHaveValue('new-project')
    await form.locator('input').nth(1).fill('custom')
    await form.locator('input').first().fill('New project 2')
    await expect(form.locator('input').nth(1)).toHaveValue('custom')
    await form.locator('input').first().fill('New project')
    await form.locator('input').nth(1).fill('new-project')
    const enabled = form.getByRole('switch', { name: 'Proje etkin' })
    await expect(enabled).toHaveAttribute('aria-checked', 'true')
    await enabled.click()
    await expect(enabled).toHaveAttribute('aria-checked', 'false')
    const placeholder = form.getByRole('button', { name: 'Resim simgesi' })
    await expect(placeholder).toHaveAttribute('aria-pressed', 'true')
    await expect(placeholder.locator('svg')).toBeVisible()
    await expect(form.locator('.artwork-grid img')).toHaveCount(0)
    await form.locator('input[type="file"]').setInputFiles({
      name: 'My aircraft.webp',
      mimeType: 'image/webp',
      buffer: Buffer.from(projectImageBase64, 'base64')
    })
    const selected = form.getByRole('button', { name: 'My aircraft' })
    await expect(form.getByAltText('Yüklenecek görsel')).toBeVisible()
    await expect(selected).toHaveCount(0)
    await form.getByRole('button', { name: 'Kataloğa yükle ve seç' }).click()
    await expect(selected).toHaveAttribute('aria-pressed', 'true')
    await placeholder.click()
    await expect(placeholder).toHaveAttribute('aria-pressed', 'true')
    await expect(selected).toHaveAttribute('aria-pressed', 'false')
    await selected.click()
    await selected.locator('img').evaluate((element: HTMLImageElement) => element.decode())
    await form.locator('.n-select').filter({ hasText: 'Modül seçin' }).click()
    await page.locator('.n-base-select-option').filter({ hasText: 'JIRA' }).click()
    await page.locator('.n-base-select-option').filter({ hasText: 'Uyumluluk dokümanları' }).click()
    await form.getByText('Entegrasyonlar', { exact: true }).click()
    await expect(form.getByText('Numaratör', { exact: true })).toBeVisible()
    await form.getByRole('checkbox', { name: 'DocProof' }).check()
    await expect(form.getByRole('checkbox', { name: 'Teamcenter' })).not.toBeChecked()
    await form.getByLabel('DOORS modül yolu').fill('/Project/Register')
    await form.getByRole('button', { name: 'Kaydet' }).click()
    await expect(page.getByRole('button', { name: 'Düzenle New project' })).toBeVisible()
    expect(api.project()).toMatchObject({
      name: 'New project',
      slug: 'new-project',
      enabled: false,
      artwork: projectImageKey,
      doors_module_path: '/Project/Register',
      capabilities: ['jira', 'compliance'],
      issue_check_providers: ['docproof']
    })
    await exportButton.hover()
    await expect(page.getByText('Tümünü dışa aktar', { exact: true })).toBeVisible()
    const download = page.waitForEvent('download')
    await exportButton.click()
    expect((await download).suggestedFilename()).toBe('aw-center-projects.v1.json')
    await page.mouse.move(0, 0)
    await page.getByRole('button', { name: 'Yeni proje' }).focus()
    await page.keyboard.press('Tab')
    await expect(importButton).toBeFocused()
    await expect(page.getByText('Dosyadan içe aktar', { exact: true })).toBeVisible()
    await importButton.press('Enter')
    await form.locator('input[type="file"]').setInputFiles({
      name: 'projects.json',
      mimeType: 'application/json',
      buffer: Buffer.from('{}')
    })
    await form.getByRole('button', { name: 'Önizle' }).click()
    await expect(form.getByText('Invalid code')).toBeAttached()
    await expect(form.getByRole('button', { name: '0 projeyi onayla' })).toBeDisabled()
    await form.locator('tr').filter({ hasText: 'first' }).getByRole('checkbox').click()
    await form.getByRole('button', { name: '1 projeyi onayla' }).click()
    await expect(form).toHaveCount(0)
    expect(api.confirmation()).toContain('["first"]')
    expect(api.confirmation()).not.toContain('second')
  })
}

test('non-admin cannot access the project catalog', async ({ page }) => {
  await openProjects(page, false, 'light')
  await expect(page).toHaveURL(/\/unauthorized/)
  await expect(page.locator('.n-menu').getByText('Administration')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Yeni proje' })).toHaveCount(0)
})

test('moves projects in catalog order and prevents moving filtered rows', async ({ page }) => {
  const items = ['first', 'second'].map((slug, index) => ({
    slug,
    name: slug,
    order: index,
    version: index + 1,
    enabled: true,
    capabilities: ['compliance']
  }))
  await openProjects(page, true, 'light', items)
  const up = page.getByRole('button', { name: 'Yukarı taşı first' })
  const down = page.getByRole('button', { name: 'Aşağı taşı first' })
  await expect(up).toBeDisabled()
  const search = page.getByPlaceholder('Ad, kod veya grup ara')
  await search.fill('first')
  await expect(down).toBeDisabled()
  await search.clear()
  await down.click()
  await expect(up).toBeEnabled()
  await expect(down).toBeDisabled()
  await expect(page.locator('tbody tr').first()).toContainText('second')
})

test('superusers edit project milestones under Sertifika', async ({ page }) => {
  const targets = { version: 1, tc_date: '2026-07-28', stc_date: '2026-08-05' }
  await openProjects(page, true, 'dark', [
    { slug: 'example', name: 'Example', version: 1, enabled: true, capabilities: ['compliance'] }
  ])
  await page.route(
    '**/api/projects/example/compliance-documents/certification-targets/',
    (route) => {
      if (route.request().method() === 'PUT') {
        expect(route.request().postDataJSON()).toEqual(targets)
        targets.version++
      }
      return route.fulfill({ json: targets })
    }
  )
  await page.getByRole('button', { name: 'Düzenle Example' }).click()
  await page.getByText('Sertifika', { exact: true }).click()
  await page.getByRole('button', { name: 'TC / STC', exact: true }).click()
  await expect(page.getByPlaceholder('TC hedef tarihi', { exact: true })).toHaveValue('28.07.2026')
  await page
    .getByRole('dialog')
    .filter({ hasText: 'Sertifikasyon hedefleri' })
    .getByRole('button', { name: 'Kaydet', exact: true })
    .click()
  await expect.poll(() => targets.version).toBe(2)
})

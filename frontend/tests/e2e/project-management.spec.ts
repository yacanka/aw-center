import { readFile } from 'node:fs/promises'
import { projectImageBase64, projectImageKey } from '../fixtures/projectArtwork'
import { expect, test, type Page } from '@playwright/test'

async function openProjects(
  page: Page,
  admin: boolean,
  theme: string,
  items: Record<string, unknown>[] = [],
  registry: Record<string, unknown>[] = [],
  language: 'tr' | 'en' = 'tr'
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
    else if (path === '/api/users/preferences/') json = { theme, language, has_particles: false }
    else if (path === '/api/projects/') json = registry
    else if (path === '/api/projects/overview/') json = []
    else if (path === '/api/projects/management/artwork/') {
      json = request.method() === 'POST' ? { key: projectImageKey, label: 'My aircraft' } : []
    } else if (path === `/api/projects/management/artwork/${projectImageKey}/`) {
      return route.fulfill({
        body: Buffer.from(projectImageBase64, 'base64'),
        contentType: 'image/webp'
      })
    } else if (path === '/api/projects/management/doors/verify/') {
      expect(request.postDataJSON()).toMatchObject({
        slug: 'new-project',
        module_path: '/Project/Register'
      })
      json = {
        id: 'verify',
        status: 'succeeded',
        kind: 'doors.run_dxl',
        download_url: '/api/jobs/verify/download/'
      }
    } else if (path === '/api/jobs/verify/download/') {
      json = {
        type: 'doors_export_target',
        module_path: '/Project/Register',
        database_id: 'test-database'
      }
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
      json = { schema_version: 2, projects: project ? [project] : items }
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
    await expect(form.getByRole('button', { name: 'Kataloğa yükle ve seç' })).toHaveCount(0)
    await expect(selected).toHaveAttribute('aria-pressed', 'true')
    await placeholder.click()
    await expect(placeholder).toHaveAttribute('aria-pressed', 'true')
    await expect(selected).toHaveAttribute('aria-pressed', 'false')
    await selected.click()
    await selected.locator('img').evaluate((element: HTMLImageElement) => element.decode())
    await form.getByText('Proje özellikleri', { exact: true }).click()
    const feature = (name: string) => form.getByRole('checkbox', { name, exact: true })
    await expect(form.getByRole('checkbox')).toHaveCount(7)
    for (const name of ['Sertifikasyon', 'Office']) await expect(feature(name)).toBeChecked()
    for (const name of ['JIRA', 'DOORS', 'DocProof', 'Teamcenter', 'Numaratör'])
      await expect(feature(name)).not.toBeChecked()
    await expect(form.getByLabel('DOORS modül yolu')).toHaveCount(0)
    await feature('JIRA').check()
    await expect(form.getByText('Alternatif adlar', { exact: true })).toHaveCount(0)
    await expect(form.getByText('JIRA bileşeni', { exact: true })).toBeVisible()
    await feature('DOORS').check()
    const formats = form.getByText('Numaratör formatları', { exact: true })
    await expect(formats).toHaveCount(0)
    await feature('Numaratör').check()
    await expect(formats).toBeVisible()
    const numberingSection = form.getByRole('button', { name: 'Numaratör', exact: true })
    await numberingSection.click()
    await expect(formats).toBeHidden()
    await numberingSection.press('Space')
    await expect(formats).toBeVisible()
    await feature('Numaratör').uncheck()
    await expect(formats).toHaveCount(0)
    await form.getByRole('checkbox', { name: 'DocProof' }).check()
    await expect(form.getByRole('checkbox', { name: 'Teamcenter' })).not.toBeChecked()
    await form.getByLabel('DOORS modül yolu').fill('/Project/Register')
    await form.getByRole('button', { name: 'Kaydet' }).click()
    await page.getByRole('button', { name: 'Hedefi onaylamadan kaydet' }).click()
    await expect(page.getByRole('button', { name: 'Düzenle New project' })).toBeVisible()
    expect(api.project()).toMatchObject({
      name: 'New project',
      slug: 'new-project',
      enabled: false,
      artwork: projectImageKey,
      doors_module_path: '/Project/Register',
      capabilities: expect.arrayContaining(['certification', 'office', 'jira', 'doors', 'docproof'])
    })
    expect(api.project()?.capabilities).toHaveLength(5)
    expect(api.project()).not.toHaveProperty('issue_check_providers')
    expect(api.project()).not.toHaveProperty('doors_export_approval')
    await exportButton.hover()
    await expect(page.getByText('Tümünü dışa aktar', { exact: true })).toBeVisible()
    const download = page.waitForEvent('download')
    await exportButton.click()
    expect((await download).suggestedFilename()).toBe('aw-center-projects.v2.json')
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
    await expect(form.getByRole('button', { name: 'Önizle' })).toHaveCount(0)
    await expect(form.getByText('Invalid code')).toBeAttached()
    await expect(form.getByRole('button', { name: '0 projeyi onayla' })).toBeDisabled()
    await form.locator('tr').filter({ hasText: 'first' }).getByRole('checkbox').click()
    await form.getByRole('button', { name: '1 projeyi onayla' }).click()
    await expect(form).toHaveCount(0)
    expect(api.confirmation()).toContain('["first"]')
    expect(api.confirmation()).not.toContain('second')
  })
}

test('cover rules are managed in the Excel tool and retain conflict recovery', async ({ page }) => {
  await openProjects(page, true, 'light')
  await expect(page.getByRole('button', { name: 'Yeni proje' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Ortak ayarlar' })).toHaveCount(0)
  const cover = { match_text: 'TC', match_label: 'Match', default_label: 'Other' }
  let version = 2
  const writes: unknown[] = []
  await page.route('**/api/projects/management/settings/', (route) => {
    const request = route.request()
    if (request.method() === 'PATCH') {
      writes.push(request.postDataJSON())
      if (version++ === 2)
        return route.fulfill({ status: 409, json: { code: 'PROJECT_CONFLICT', detail: 'Changed' } })
    }
    return route.fulfill({ json: { version, cover_pages: cover } })
  })
  await page.goto('/app/compdocs/coverpagecreator')
  await expect(page.getByText('Excel’den toplu kapak oluşturma')).toBeVisible()
  await page.getByRole('button', { name: 'Kapak ayarları' }).click()
  const drawer = page.locator('.n-drawer-content')
  await expect(drawer.getByRole('textbox')).toHaveCount(3)
  await expect(drawer.getByText(/Güvenilen ağ klasörleri|Klasör ekle/)).toHaveCount(0)
  const save = drawer.getByRole('button', { name: 'Kaydet' })
  await drawer.getByRole('textbox').first().fill('STC')
  await save.click()
  await drawer.getByRole('button', { name: /Reload settings|Ayarları yenile/ }).click()
  await drawer.getByRole('button', { name: /Replace draft|Taslağı güncel/ }).click()
  await expect(drawer.getByRole('textbox').first()).toHaveValue('TC')
  await save.click()
  await expect(drawer).toBeHidden()
  await expect(page.getByText('Kapak ayarları kaydedildi.')).toBeVisible()
  expect(writes).toEqual([
    { version: 2, cover_pages: { ...cover, match_text: 'STC' } },
    { version: 3, cover_pages: cover }
  ])
})

test('the Excel cover tool hides administrative rules from a project viewer', async ({ page }) => {
  await openProjects(
    page,
    false,
    'dark',
    [],
    [
      {
        slug: 'example',
        name: 'Example',
        capabilities: ['certification', 'office'],
        roles: { compliance: 'viewer', organization: null, jira: null }
      }
    ]
  )
  let requests = 0
  await page.route('**/api/projects/management/settings/', (route) => {
    requests++
    return route.fulfill({ status: 403 })
  })
  await page.goto('/app/compdocs/coverpagecreator')
  await expect(page.getByText('Excel’den toplu kapak oluşturma')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Kapak ayarları' })).toHaveCount(0)
  expect(requests).toBe(0)
})

test('an active project can have no features and stays empty when reopened', async ({ page }) => {
  const api = await openProjects(page, true, 'light')
  await page.getByRole('button', { name: 'Yeni proje' }).click()
  const form = page.locator('.n-drawer-content')
  await form.locator('input').first().fill('Empty')
  const tab = form.getByText('Proje özellikleri', { exact: true })
  await tab.click()
  for (const name of ['Sertifikasyon', 'Office'])
    await form.getByRole('checkbox', { name, exact: true }).uncheck()
  const numbering = form.getByRole('checkbox', { name: 'Numaratör', exact: true })
  await numbering.check()
  await expect(form.getByText('Numaratör formatları')).toBeVisible()
  await numbering.uncheck()
  await expect(form.getByText('Numaratör formatları')).toHaveCount(0)
  await form.getByRole('button', { name: 'Kaydet' }).click()
  await page.getByRole('button', { name: 'Düzenle Empty' }).click()
  expect(api.project()).toMatchObject({ enabled: true, capabilities: [] })
  await tab.click()
  await expect(form.getByRole('checkbox', { checked: false })).toHaveCount(7)
  await expect(form.getByText('TC sertifikası', { exact: true })).toHaveCount(0)
  await expect(form.getByText('Sertifika', { exact: true })).toHaveCount(0)
  const item = {
    name: 'Empty',
    slug: 'empty',
    capabilities: ['certification'],
    roles: { compliance: 'manager', organization: 'manager', jira: null }
  }
  await page.route('**/api/projects/management/items/empty/', (route) => {
    expect(route.request().method()).toBe('PATCH')
    expect(route.request().postDataJSON()).toMatchObject({
      version: 1,
      capabilities: item.capabilities
    })
    Object.assign(api.project()!, { capabilities: item.capabilities, version: 2 })
    return route.fulfill({ json: api.project() })
  })
  await page.route('**/api/projects/', (route) => route.fulfill({ json: [item] }))
  await page.route('**/api/organization/directory/', (route) =>
    route.fulfill({
      json: {
        can_manage: true,
        projects: [
          {
            slug: item.slug,
            name: item.name,
            can_manage: true,
            can_manage_people: true,
            can_manage_access: true,
            can_import_panels: false
          }
        ],
        results: []
      }
    })
  )
  await form.getByRole('checkbox', { name: 'Sertifikasyon', exact: true }).press('Space')
  await Promise.all([
    page.waitForResponse('**/api/projects/'),
    form.getByRole('button', { name: 'Kaydet' }).click()
  ])
  await expect(page.locator('tbody tr').filter({ hasText: 'Empty' })).toContainText('Sertifikasyon')
  await page.goto('/app/organization')
  await expect(page.getByRole('button', { name: 'İçe aktar' })).toBeVisible()
  await page.locator('label').getByText('Proje Organizasyonu', { exact: true }).click()
  await page.locator('label').getByText('Paneller', { exact: true }).click()
  await expect(page.getByRole('button', { name: 'Yeni panel' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Excel’den içe aktar' })).toHaveCount(0)
})

for (const [width, theme] of [
  [1440, 'dark'],
  [390, 'light']
] as const) {
  test(`verifies an existing DOORS path and requires explicit approval at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    const path = '/Project/Approved/Register'
    const item = {
      slug: 'example',
      name: 'Example',
      version: 3,
      enabled: true,
      capabilities: ['certification', 'doors'],
      doors_module_path: path,
      doors_module_path_editable: true
    }
    await openProjects(page, true, theme, [item])
    let saved: Record<string, unknown> | undefined
    let attempt = 0
    await page.route('**/api/projects/management/doors/verify/', (route) => {
      const request = route.request()
      expect(request.headers()['idempotency-key']).toBeTruthy()
      expect(request.postDataJSON()).toEqual({ slug: 'example', version: 3, module_path: path })
      return route.fulfill({
        json: { id: 'check-' + ++attempt, kind: 'doors.run_dxl', status: 'queued' }
      })
    })
    await page.route('**/api/jobs/check-*/', (route) =>
      route.fulfill({
        json:
          attempt === 1
            ? {
                id: 'check-1',
                kind: 'doors.run_dxl',
                status: 'failed',
                error_code: 'DOORS_OPEN_MODULE'
              }
            : {
                id: 'check-' + attempt,
                kind: 'doors.run_dxl',
                status: 'succeeded',
                download_url: '/api/jobs/check-' + attempt + '/download/'
              }
      })
    )
    await page.route('**/api/jobs/check-*/download/', (route) =>
      route.fulfill({
        json: {
          type: 'doors_export_target',
          module_path: path,
          database_id: 'test-database'
        }
      })
    )
    await page.route('**/api/projects/management/items/example/', (route) => {
      saved = route.request().postDataJSON()
      return route.fulfill({ json: { ...item, ...saved, version: 4 } })
    })
    await page.getByRole('button', { name: 'Düzenle Example' }).click()
    const form = page.locator('.n-drawer-content')
    await form.getByText('Proje özellikleri', { exact: true }).click()
    const editable = form.getByRole('checkbox', { name: /Kullanıcılar içe ve dışa/ })
    const doors = form.getByRole('button', { name: 'DOORS', exact: true })
    await expect(doors).toHaveAttribute('aria-expanded', 'false')
    await doors.click()
    await expect(doors).toHaveAttribute('aria-expanded', 'true')
    await expect(editable).toBeChecked()
    await editable.uncheck()
    const verify = form.getByRole('button', { name: 'Modülü doğrula ve hedefi incele' })
    await verify.click()
    await expect(form.getByText('DOORS modülü doğrulanıyor…')).toBeVisible()
    await expect(form.getByText(/DOORS modülü açılamadı/)).toBeVisible()
    expect(saved).toBeUndefined()
    await verify.click()
    const review = page.getByRole('dialog').filter({ hasText: 'DOORS hedefini onayla' })
    await expect(review.getByText('test-database', { exact: true })).toBeVisible()
    await expect(review.getByText('/Project/Approved', { exact: true })).toBeVisible()
    await expect(review.getByText(path, { exact: true })).toBeVisible()
    await page.screenshot({
      path: `test-results/doors-approval-${theme}-${width}.png`,
      animations: 'disabled'
    })
    await review.getByRole('button', { name: 'Vazgeç' }).click()
    await expect(review).toBeHidden()
    expect(saved).toBeUndefined()
    await verify.click()
    await review.getByRole('button', { name: 'Hedefi onayla ve kaydet' }).click()
    await expect(form).toHaveCount(0)
    expect(saved).toMatchObject({
      version: 3,
      doors_module_path: path,
      doors_module_path_editable: false,
      doors_export_approval: { job_id: 'check-3', confirmed: true }
    })
    expect(JSON.stringify(saved)).not.toContain('test-database')
  })
}

test('dashboard JSON requires one project with document access', async ({ page }) => {
  const registry = ['alpha', 'beta', 'other'].map((slug) => ({
    slug,
    name: slug.toUpperCase(),
    capabilities: ['certification'],
    roles: { compliance: slug === 'other' ? null : 'viewer', organization: 'manager', jira: null }
  }))
  await openProjects(page, true, 'light', [], registry)
  await page.getByRole('main').getByText('Pano', { exact: true }).click()
  const download = page.getByRole('button', { name: 'Pano JSON dosyasını indir' })
  await expect(download).toBeDisabled()
  const web = page.getByRole('button', { name: 'Web Dashboard JSON indir' })
  const exported = {
    format: 'certification-dashboard-web',
    schema_version: 1,
    projects: [{ slug: 'alpha' }, { slug: 'beta' }]
  }
  await page.route('**/api/compliance/dashboard/web-export/**', async (route) => {
    expect(new URL(route.request().url()).search).toBe('')
    await route.fulfill({ json: exported })
  })
  const file = page.waitForEvent('download')
  await web.click()
  const snapshot = await file
  expect(snapshot.suggestedFilename()).toBe('certification-dashboard-web.json')
  expect(JSON.parse(await readFile(await snapshot.path(), 'utf8'))).toEqual(exported)
  await expect(download).toBeDisabled()
  await page.getByLabel('Pano JSON projesi', { exact: true }).click()
  await expect(page.locator('.n-base-select-option')).toHaveText(['ALPHA', 'BETA'])
  await page.locator('.n-base-select-option').filter({ hasText: 'BETA' }).click()
  const request = page.waitForRequest('**/api/compliance/dashboard/export/**')
  await download.click()
  expect(new URL((await request).url()).search).toBe('?project=beta')
})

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
    capabilities: ['certification']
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

test('feature labels wrap within the same column without pushing adjacent cells', async ({
  page
}) => {
  await page.setViewportSize({ width: 1260, height: 900 })
  const item = {
    slug: 'simple',
    name: 'Simple',
    enabled: true,
    version: 1,
    capabilities: ['office']
  }
  await openProjects(page, true, 'light', [
    item,
    {
      ...item,
      slug: 'full',
      name: 'Full',
      capabilities: [
        'certification',
        'office',
        'doors',
        'docproof',
        'jira',
        'teamcenter',
        'numarator'
      ]
    }
  ])
  const rows = page.locator('tbody tr')
  const features = rows.nth(1).getByRole('cell').nth(3)
  await expect(features.locator('.n-tag')).toHaveCount(7)
  const geometry = await rows.evaluateAll((items) =>
    items.map((row) => {
      const cell = row.children[3]
      return {
        height: row.clientHeight,
        left: cell.getBoundingClientRect().left,
        width: cell.clientWidth,
        overflow: cell.scrollWidth - cell.clientWidth
      }
    })
  )
  expect(geometry[1].height).toBeGreaterThan(geometry[0].height)
  expect(geometry[1].width).toBe(geometry[0].width)
  expect(geometry[1].left).toBe(geometry[0].left)
  expect(geometry[1].overflow).toBe(0)
  await expect(page.getByRole('button', { name: 'Düzenle Full' })).toBeInViewport()
})

for (const method of ['picker', 'drop'] as const) {
  test(`multiple project images upload once via ${method} and keep the first success selected`, async ({
    page
  }) => {
    await openProjects(page, true, 'dark')
    const received: string[] = []
    await page.route('**/api/projects/management/artwork/', (route) => {
      if (route.request().method() !== 'POST') return route.fulfill({ json: [] })
      const name =
        route
          .request()
          .postDataBuffer()
          ?.toString()
          .match(/filename="([^"]+)"/)?.[1] ?? ''
      received.push(name)
      if (name === 'rejected.webp')
        return route.fulfill({
          status: 400,
          json: { detail: 'Invalid image', code: 'INVALID_IMAGE' }
        })
      const key = 'img-' + name[0].repeat(28)
      return route.fulfill({ json: { key, label: name } })
    })
    await page.route('**/api/projects/management/artwork/img-*/', (route) =>
      route.fulfill({
        contentType: 'image/webp',
        body: Buffer.from(projectImageBase64, 'base64')
      })
    )
    await page.getByRole('button', { name: 'Yeni proje' }).click()
    const form = page.getByRole('dialog')
    const picker = form.getByRole('button', { name: 'Görselleri sürükleyin veya seçin' })
    await expect(picker).toBeEnabled()
    const files = ['empty.webp', 'a.webp', 'rejected.webp', 'b.webp'].map((name) => ({
      name,
      mimeType: 'image/webp',
      buffer: name === 'empty.webp' ? Buffer.alloc(0) : Buffer.from(projectImageBase64, 'base64')
    }))
    if (method === 'picker') {
      const open = page.waitForEvent('filechooser')
      await picker.click()
      const chooser = await open
      expect(chooser.isMultiple()).toBe(true)
      await chooser.setFiles(files)
    } else {
      await form.locator('.n-upload-dragger').drop({ files })
    }
    await expect(form.getByRole('button', { name: 'a.webp' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    await expect(form.getByRole('button', { name: 'b.webp' })).toHaveAttribute(
      'aria-pressed',
      'false'
    )
    await expect(form.getByText('empty.webp', { exact: true })).toBeVisible()
    await expect(form.getByText('rejected.webp', { exact: true })).toBeVisible()
    expect(received).toEqual(['a.webp', 'rejected.webp', 'b.webp'])
  })
}

test('English labels preserve project data, dates and cover settings', async ({ page }) => {
  await openProjects(
    page,
    true,
    'light',
    [
      {
        slug: 'example',
        name: 'Örnek',
        version: 2,
        enabled: true,
        capabilities: ['certification', 'office', 'doors', 'jira', 'numarator'],
        jira_component: 'Uçuş Testleri'
      }
    ],
    [],
    'en'
  )
  await page.route('**/api/projects/example/compliance-documents/certification-targets/', (route) =>
    route.fulfill({ json: { tc_date: '2026-07-28', stc_date: null, version: 1 } })
  )
  await page.getByRole('button', { name: 'Edit Örnek' }).click()
  const form = page.getByRole('dialog')
  await form.getByText('Project features', { exact: true }).click()
  await expect(form.locator('.feature-sections .section-title')).toHaveText([
    'Certification',
    'JIRA and DCC',
    'DOORS',
    'Document numbering'
  ])
  await form.getByRole('button', { name: 'Certification', exact: true }).click()
  await expect(form.getByText('Cover page template', { exact: true })).toBeVisible()
  await expect(form.getByText('28.07.2026', { exact: true })).toBeVisible()
  await form.getByRole('button', { name: 'JIRA and DCC', exact: true }).click()
  await expect(form.getByPlaceholder('e.g. Flight Tests')).toHaveValue('Uçuş Testleri')
  await form.getByRole('button', { name: 'DOORS', exact: true }).click()
  await expect(form.getByText('Default module path', { exact: true })).toBeVisible()
  await page.route('**/api/projects/management/settings/', (route) =>
    route.fulfill({
      json: {
        version: 1,
        cover_pages: { match_text: 'TC', match_label: 'Örnek', default_label: 'Diğer' }
      }
    })
  )
  await page.goto('/app/compdocs/coverpagecreator')
  await page.getByRole('button', { name: 'Cover settings' }).click()
  for (const label of ['Search text', 'Matching label', 'Default label'])
    await expect(page.locator('.n-drawer-content').getByText(label, { exact: true })).toBeVisible()
})

test('project sections expand independently and retain JIRA settings on save', async ({ page }) => {
  const item = {
    slug: 'example',
    name: 'Example',
    version: 1,
    enabled: true,
    capabilities: ['certification', 'office', 'doors', 'jira', 'numarator'],
    jira_component: 'Uçuş Testleri',
    aliases: ['Flight Tests']
  }
  await openProjects(page, true, 'dark', [item])
  let saved: Record<string, unknown> | undefined
  await page.route('**/api/projects/management/items/example/', (route) => {
    saved = route.request().postDataJSON()
    return route.fulfill({ json: { ...item, ...saved, version: 2 } })
  })
  await page.getByRole('button', { name: 'Düzenle Example' }).click()
  const form = page.getByRole('dialog')
  await form.getByText('Proje özellikleri', { exact: true }).click()
  const jira = form.getByRole('button', { name: 'JIRA ve DCC', exact: true })
  await expect(form.locator('.feature-sections .section-title')).toHaveText([
    'Sertifikasyon',
    'JIRA ve DCC',
    'DOORS',
    'Numaratör'
  ])
  const component = form.getByPlaceholder('Örn. Uçuş Testleri')
  const certification = form.getByRole('button', { name: 'Sertifikasyon', exact: true })
  await expect(jira).toHaveAttribute('aria-expanded', 'false')
  await expect(certification).toHaveAttribute('aria-expanded', 'false')
  await jira.click()
  await certification.click()
  await expect(form.getByText('Alternatif adlar')).toHaveCount(0)
  await expect(form.getByText('Flight Tests')).toHaveCount(0)
  await expect(component).toHaveValue(item.jira_component)
  await component.fill('Uçuş Ekibi')
  await form.getByRole('button', { name: 'JIRA ve DCC yardımı' }).click()
  await expect(jira).toHaveAttribute('aria-expanded', 'true')
  await jira.press('Enter')
  await expect(component).toBeHidden()
  await expect(certification).toHaveAttribute('aria-expanded', 'true')
  await jira.click()
  await expect(component).toHaveValue('Uçuş Ekibi')
  await form.getByRole('button', { name: 'Kaydet', exact: true }).click()
  await expect
    .poll(() => saved)
    .toMatchObject({ jira_component: 'Uçuş Ekibi', aliases: item.aliases })
})

for (const method of ['drop', 'picker']) {
  test(`certification saves a project Word cover template once via ${method}`, async ({ page }) => {
    const item = {
      slug: 'example',
      name: 'Example',
      version: 3,
      enabled: true,
      capabilities: ['certification', 'office'],
      cover_template_name: ''
    }
    await openProjects(page, true, method === 'drop' ? 'light' : 'dark', [item])
    let calls = 0
    await page.route('**/api/projects/management/items/example/cover-template/', (route) => {
      calls++
      expect(route.request().method()).toBe('POST')
      const data = route.request().postDataBuffer()?.toString()
      expect(data).toContain('cover.docx')
      expect(data).toContain('name="version"\r\n\r\n3')
      item.version++
      item.cover_template_name = 'cover.docx'
      return route.fulfill({ json: item })
    })
    const openSection = async () => {
      await page.getByRole('button', { name: 'Düzenle Example' }).click()
      await page.getByRole('dialog').getByText('Proje özellikleri', { exact: true }).click()
      await page.getByRole('button', { name: 'Sertifikasyon', exact: true }).click()
    }
    await openSection()
    const picker = page.getByRole('button', { name: 'DOCX’i sürükleyin veya seçin' })
    await expect(picker).toBeEnabled()
    const file = {
      name: 'cover.docx',
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      buffer: Buffer.from('mock-docx')
    }
    if (method === 'drop') {
      await page
        .locator('.n-upload-dragger')
        .filter({ has: picker })
        .drop({ files: [file] })
    } else {
      const chooser = page.waitForEvent('filechooser')
      await picker.click()
      await (await chooser).setFiles(file)
    }
    await expect(page.getByText('Kapak sayfası şablonu yüklendi.')).toBeVisible()
    await openSection()
    await expect(page.getByText('cover.docx', { exact: true })).toBeVisible()
    expect(calls).toBe(1)
  })
}

test('certification controls the PDF and milestone fields under project features', async ({
  page
}) => {
  const targets = { version: 1, tc_date: '2026-07-28', stc_date: '2026-08-05' }
  await openProjects(page, true, 'dark', [
    {
      slug: 'example',
      name: 'Example',
      version: 1,
      enabled: true,
      capabilities: ['certification', 'office']
    }
  ])
  await page.route(
    '**/api/projects/example/compliance-documents/certification-targets/',
    (route) => {
      if (route.request().method() === 'PUT') {
        expect(route.request().postDataJSON()).toEqual({ ...targets, tc_date: '2026-07-29' })
        targets.tc_date = '2026-07-29'
        targets.version++
      }
      return route.fulfill({ json: targets })
    }
  )
  await page.getByRole('button', { name: 'Düzenle Example' }).click()
  await expect(page.getByText('Sertifika', { exact: true })).toHaveCount(0)
  await page.getByRole('dialog').getByText('Proje özellikleri', { exact: true }).click()
  const feature = page.getByRole('checkbox', { name: 'Sertifikasyon', exact: true })
  await expect(page.getByRole('button', { name: 'Sertifikayı yükle' })).toHaveCount(0)
  const upload = page.getByRole('button', { name: 'PDF’i sürükleyin veya seçin' })
  const section = page.getByRole('button', { name: 'Sertifikasyon', exact: true })
  await expect(section).toHaveAttribute('aria-expanded', 'false')
  await expect(upload).toBeHidden()
  await section.click()
  await expect(upload).toBeEnabled()
  await expect(page.getByText('28.07.2026', { exact: true })).toBeVisible()
  await feature.uncheck()
  await expect(upload).toHaveCount(0)
  await expect(section).toHaveCount(0)
  await feature.check()
  await expect(section).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByRole('button', { name: 'DOCX’i sürükleyin veya seçin' })).toBeEnabled()
  await expect(page.getByText(/Yeniden açılan özelliklerde/)).toHaveCount(0)
  await expect(upload).toBeEnabled()
  await page.getByRole('button', { name: 'Tarihleri düzenle', exact: true }).click()
  await expect(page.getByPlaceholder('TC hedef tarihi', { exact: true })).toHaveValue('28.07.2026')
  await page.getByPlaceholder('TC hedef tarihi', { exact: true }).click()
  await page
    .locator('.n-date-panel-date:not(.n-date-panel-date--excluded)')
    .filter({ hasText: /^29$/ })
    .click()
  await page
    .getByRole('dialog')
    .filter({ has: page.getByPlaceholder('TC hedef tarihi', { exact: true }) })
    .getByRole('button', { name: 'Kaydet', exact: true })
    .click()
  await expect.poll(() => targets.version).toBe(2)
  await expect(page.getByText('29.07.2026', { exact: true })).toBeVisible()
  let uploads = 0
  await page.route('**/api/projects/management/items/example/certificate/', (route) => {
    uploads++
    expect(route.request().postDataBuffer()?.toString()).toContain('example.pdf')
    return route.fulfill({ json: { version: 2, has_tc_certificate: true } })
  })
  await page.locator('.n-drawer-content input[type=file][accept=".pdf"]').setInputFiles({
    name: 'empty.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.alloc(0)
  })
  await expect(page.getByText(/non-empty PDF|boş olmayan bir PDF/i)).toBeVisible()
  expect(uploads).toBe(0)
  const chooser = page.waitForEvent('filechooser')
  await upload.click()
  await (
    await chooser
  ).setFiles({
    name: 'example.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.7')
  })
  await expect(page.getByText('TC sertifikası yüklendi.')).toBeVisible()
  expect(uploads).toBe(1)
})

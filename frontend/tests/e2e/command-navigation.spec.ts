import { projectImageBase64, projectImageKey } from '../fixtures/projectArtwork'
import { readFile } from 'node:fs/promises'
import { dashboardRiskPage, dashboardSummary } from '../fixtures/compdocDashboard.fixtures'
import { expect, test, type Page } from '@playwright/test'

const newComplianceProjects = [
  ['bkm', 'BKM'],
  ['mmu', 'MMU'],
  ['ogm_sah_10_ton_gmh', 'OGM SAH / 10 TON GMH']
] as const

for (const theme of ['light', 'dark'] as const) {
  for (const width of [320, 1440]) {
    test(`quick command reserves shell space in ${theme} at ${width}px`, async ({
      page
    }, testInfo) => {
      await page.setViewportSize({ width, height: 768 })
      await routeShellApi(page, theme)
      await page.goto('/app/home')

      const trigger = page.getByRole('button', { name: /Quick command/ })
      await expect(trigger).toBeVisible()
      const triggerBounds = await trigger.boundingBox()
      const contentBounds = await page.locator('.protected-content').boundingBox()
      const assistantBounds = await page
        .getByRole('button', { name: 'Open AW Center Assistant' })
        .boundingBox()
      const footerBounds = await page.locator('.protected-footer').boundingBox()
      const accountBounds = await page
        .getByRole('button', { name: /^Account and settings:/ })
        .boundingBox()
      expect(triggerBounds).not.toBeNull()
      expect(contentBounds).not.toBeNull()
      expect(assistantBounds).not.toBeNull()
      expect(footerBounds).not.toBeNull()
      expect(accountBounds).not.toBeNull()
      expect(contentBounds!.y + contentBounds!.height).toBeLessThanOrEqual(triggerBounds!.y)
      expect(triggerBounds!.y + triggerBounds!.height).toBeLessThanOrEqual(
        footerBounds!.y + footerBounds!.height
      )
      expect(Math.abs(triggerBounds!.y - assistantBounds!.y)).toBeLessThanOrEqual(1)
      expect(triggerBounds!.x + triggerBounds!.width + 8).toBeLessThanOrEqual(assistantBounds!.x)
      expect(Math.abs(footerBounds!.y - accountBounds!.y)).toBeLessThanOrEqual(1)
      expect(Math.abs(footerBounds!.height - accountBounds!.height)).toBeLessThanOrEqual(1)
      expect(triggerBounds!.x).toBeGreaterThanOrEqual(64)
      expect(triggerBounds!.x + triggerBounds!.width).toBeLessThanOrEqual(width)
      expect(triggerBounds!.height).toBeGreaterThanOrEqual(width < 600 ? 44 : 32)
      expect(footerBounds!.height).toBeLessThanOrEqual(width < 600 ? 70 : 60)
      await expect(trigger).toHaveText('Quick command')

      const assistant = page.locator('.assistant-trigger')
      await expect(assistant.locator('svg')).toBeVisible()
      await expect(trigger.locator('svg')).toBeVisible()
      await expect(page.locator('.profile-trigger')).toHaveAttribute('title', /AW Center v\d/)
      await assistant.hover()
      await expect
        .poll(() => assistant.evaluate((el) => getComputedStyle(el, '::before').animationName))
        .toContain('assistant-glow')
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await expect
        .poll(() => assistant.evaluate((el) => getComputedStyle(el, '::before').animationName))
        .toBe('none')
      await trigger.click()
      const search = page.getByRole('combobox', { name: 'Search application commands' })
      await expect(search).toBeFocused()
      await expect(page.locator('.command-shortcut')).toBeVisible()
      await page.screenshot({
        path: testInfo.outputPath('command-dialog.png'),
        animations: 'disabled'
      })
      await search.press('ArrowDown')
      await expect(search).toHaveAttribute('aria-activedescendant', 'command-option-1')
      await expect(page.locator('#command-option-1')).toHaveAttribute('aria-selected', 'true')
      await search.fill('PDF Split')
      await search.press('Enter')
      await expect(page).toHaveURL(/\/app\/pdf\/split$/)
      await expect(search).not.toBeVisible()

      for (const shortcut of ['Control+k', 'Meta+k']) {
        await page.keyboard.press(shortcut)
        await expect(search).toBeFocused()
        await page.keyboard.press('Escape')
        await expect(search).not.toBeVisible()
      }

      const dimensions = await page.evaluate(() => ({
        scroll: document.documentElement.scrollWidth,
        width: document.documentElement.clientWidth
      }))
      expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
      await page.screenshot({ path: testInfo.outputPath('command-shell.png') })
    })
  }
}

test('Jira navigation renders a theme-inheriting decorative vector icon', async ({ page }) => {
  await routeShellApi(page, 'light')
  await page.goto('/app/home')
  const jira = page.locator('.n-menu-item-content').filter({ hasText: /^JIRA Tools$/ })
  const svg = jira.locator('.n-menu-item-content__icon svg')
  await expect(svg).toBeVisible()
  await expect(svg).toHaveAttribute('aria-hidden', 'true')
  await expect(svg).toHaveAttribute('focusable', 'false')
  await expect(svg.locator('path')).toHaveAttribute('fill', 'currentColor')
  await jira.click()
  await page.getByRole('menuitem', { name: 'Track Issues', exact: true }).click()
  await expect(page.getByRole('menuitem', { name: 'Workspace', exact: true })).toHaveCount(0)
  await expect(page).toHaveURL(/\/app\/jira\?jira_tab=watcher$/)
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`compliance families and standalone projects render in ${theme} at ${width}px`, async ({
      page
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 })
      await routeShellApi(page, theme, true)
      await page.goto('/app/home')
      await page
        .locator('.n-menu-item-content')
        .filter({ hasText: /^Dashboard$/ })
        .click()
      await expect(page.locator('.project-label')).toHaveText([
        'MMU',
        'Hürjet',
        'Hürkuş-2',
        'Gökbey Sivil',
        'Gökbey Jandarma',
        'OGM SAH / 10 TON GMH',
        'Özgür',
        'Havasoj',
        'BKM'
      ])
      for (const name of [
        'Özgür',
        'Gökbey Jandarma',
        'Gökbey Sivil',
        'Havasoj',
        'Hürkuş-2',
        'Hürjet',
        'MMU',
        'OGM SAH / 10 TON GMH'
      ]) {
        const card = page.locator('.project-card').filter({ hasText: name })
        await expect(card).toBeVisible()

        if (name === 'MMU') {
          await expect(card.locator('.artwork svg')).toBeVisible()
          await expect(card.locator('img')).toHaveCount(0)
          continue
        }
        const artwork = card.locator('img')
        await expect(artwork).toHaveAttribute('alt', '')
        await expect
          .poll(() =>
            artwork.evaluate((image: HTMLImageElement) => {
              if (!image.complete || !image.naturalWidth) return false
              const canvas = document.createElement('canvas')
              const context = canvas.getContext('2d')!
              context.drawImage(image, 0, 0, 1, 1, 0, 0, 1, 1)
              return context.getImageData(0, 0, 1, 1).data[3] === 0
            })
          )
          .toBe(true)
      }
      const bkm = page.getByRole('link', { name: 'BKM', exact: true })
      const bkmPhoto = bkm.locator('img')
      await expect(bkm).toBeVisible()
      await expect(bkmPhoto).toHaveAttribute('alt', '')
      await expect(bkmPhoto).toHaveAttribute('src', /^blob:/)
      await expect
        .poll(() => bkmPhoto.evaluate((image: HTMLImageElement) => image.naturalWidth))
        .toBeGreaterThan(0)
      await expect(page.getByRole('link', { name: 'Görsel kaynakları' })).toHaveCount(0)
      const hasHorizontalOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1
      )
      expect(hasHorizontalOverflow).toBe(false)
      await page.mouse.move(0, 0)
      await page.screenshot({
        path: testInfo.outputPath('certification-projects.png'),
        animations: 'disabled'
      })
      await page.getByRole('button', { name: 'Özgür', exact: true }).click()
      const dialog = page.getByRole('dialog')
      await expect(dialog).toHaveCSS('opacity', '1')
      const projectCard = dialog.getByRole('link', { name: 'HYS', exact: true })
      await expect(projectCard).toHaveCSS('border-top-style', 'solid')
      await expect(projectCard).not.toHaveAttribute('target')
      await expect(projectCard).not.toHaveAttribute('rel')
      await expect(projectCard).toHaveAccessibleDescription('')
      const branches = dialog.getByRole('link')
      await expect(branches).toHaveText(['Blok 30', 'Blok 40/50', 'HYS', 'AESA'])
      const rows = await Promise.all((await branches.all()).map((row) => row.boundingBox()))
      for (let index = 1; index < rows.length; index++) {
        expect(rows[index]!.x).toBeCloseTo(rows[0]!.x, 0)
        expect(rows[index]!.width).toBeCloseTo(rows[0]!.width, 0)
        expect(rows[index]!.y).toBeGreaterThanOrEqual(rows[index - 1]!.y + rows[index - 1]!.height)
      }
      await page.screenshot({
        path: testInfo.outputPath('certification-project-picker.png'),
        animations: 'disabled'
      })
      await projectCard.press('Enter')
      await expect(page).toHaveURL(/compdocs\/hys\/dashboard$/)
      await expect(dialog).toBeHidden()
      expect(page.context().pages()).toHaveLength(1)
      const projectSelection = page.getByRole('link', { name: 'Proje seçimi' })
      const projectDocuments = page.getByRole('link', { name: 'Proje dokümanları' })
      await expect(projectSelection).toBeVisible()
      await expect(projectDocuments).toBeVisible()
      if (width === 390) {
        const selectionBounds = (await projectSelection.boundingBox())!
        const documentsBounds = (await projectDocuments.boundingBox())!
        expect(selectionBounds.height).toBeGreaterThanOrEqual(44)
        expect(Math.abs(selectionBounds.y - documentsBounds.y)).toBeLessThanOrEqual(1)
      }
      await expect(page.getByText('Panel breakdown', { exact: true })).toBeVisible()
      const dashboardTitle = page.getByRole('heading', { name: 'HYS · Certification Dashboard' })
      const headingSize = await dashboardTitle.evaluate((node) => getComputedStyle(node).fontSize)
      const toolbarStyle = await page.locator('.dashboard-toolbar').evaluate((node) => {
        const style = getComputedStyle(node)
        return { background: style.backgroundColor, radius: style.borderRadius }
      })
      await page.screenshot({
        path: testInfo.outputPath('certification-project-navigation.png'),
        animations: 'disabled'
      })
      await projectDocuments.click()
      await expect(page).toHaveURL(/compdocs\/hys$/)
      const projectCharts = page.getByRole('link', { name: 'Project Dashboard' })
      await expect(projectCharts).toBeVisible()
      if (width === 390) {
        expect((await projectCharts.boundingBox())!.height).toBeGreaterThanOrEqual(44)
      }
      const registerTitle = page.getByRole('heading', {
        name: 'HYS · Compliance Docs',
        exact: true
      })
      await expect(registerTitle).toHaveCSS('font-size', headingSize)
      for (const surface of ['.register-card', '.compdoc-grid']) {
        await expect(page.locator(surface)).toHaveCSS('background-color', toolbarStyle.background)
        await expect(page.locator(surface)).toHaveCSS('border-radius', toolbarStyle.radius)
      }
      await expect(page.locator('.certification-empty')).toHaveText('No documents yet')
      await page.screenshot({
        path: testInfo.outputPath('certification-documents-navigation.png'),
        animations: 'disabled'
      })
      await projectCharts.click()
      await expect(page).toHaveURL(/compdocs\/hys\/dashboard$/)
      await projectSelection.press('Enter')
      await expect(page).toHaveURL(/compdocs\/home$/)
      await page.getByRole('button', { name: 'Hürjet', exact: true }).click()
      const hrj = page.getByRole('dialog', { name: 'Hürjet' }).getByRole('link', { name: 'HRJ' })
      await expect(hrj).toHaveAttribute('href', /\/compdocs\/hrj\/dashboard$/)
      await hrj.press('Enter')
      await expect(page).toHaveURL(/compdocs\/hrj\/dashboard$/)
      expect(page.context().pages()).toHaveLength(1)
    })
  }
}

for (const [slug, name] of newComplianceProjects) {
  test(`${name} opens its dashboard and compliance documents`, async ({ page }) => {
    await routeShellApi(page, 'light', true)
    await page.goto('/app/compdocs/home')
    const link = page.getByRole('link', { name, exact: true })
    await expect(link).not.toHaveAttribute('target')
    await link.click()
    expect(page.context().pages()).toHaveLength(1)
    await expect(page).toHaveURL(`/app/compdocs/${slug}/dashboard`)
    await expect(
      page.getByRole('heading', { name: `${name} · Certification Dashboard` })
    ).toBeVisible()
    await expect(page.getByText('Panel breakdown', { exact: true })).toBeVisible()
    await page.getByRole('link', { name: 'Proje dokümanları' }).click()
    await expect(page).toHaveURL(`/app/compdocs/${slug}`)
    await expect(page.getByText('No documents yet', { exact: true })).toBeVisible()
  })
}

test('project selection retries a failed catalog and handles an empty catalog', async ({
  page
}) => {
  await routeShellApi(page, 'light')
  let available = false
  await page.route('**/api/projects/', (route) =>
    route.fulfill(
      available ? { json: [] } : { status: 503, json: { detail: 'Catalog unavailable' } }
    )
  )
  await page.goto('/app/compdocs/home')
  const retry = page.getByRole('button', { name: 'Tekrar dene' })
  await expect(retry).toBeVisible()
  available = true
  await retry.click()
  await expect(page.getByText('Erişebileceğiniz proje bulunmuyor.')).toBeVisible()
})

test('a restricted project URL requests no analytics', async ({ page }) => {
  await routeShellApi(page, 'light')
  const analytics: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/compliance-documents/dashboard/')) analytics.push(request.url())
  })
  await page.goto('/app/compdocs/mmu/dashboard')
  await expect(page.getByText('Bu projeye erişiminiz yok.')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Proje dokümanları' })).toHaveCount(0)
  expect(analytics).toEqual([])
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`dashboard JSON download in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 850 })
      await routeShellApi(page, theme)
      const snapshot = { schema_version: 1, generated_at: '2026-11-30T12:00:00Z', projects: [] }
      let fail = true
      let releaseRequest!: () => void
      const pendingRequest = new Promise<void>((resolve) => (releaseRequest = resolve))
      await page.route('**/api/compliance/dashboard/export/?*', async (route) => {
        expect(route.request().method()).toBe('GET')
        expect(new URL(route.request().url()).search).toBe('?project=aesa')
        if (fail) {
          await pendingRequest
          fail = false
          return route.fulfill({
            status: 503,
            json: { detail: 'Özet hazırlanamadı.', code: 'SERVICE_UNAVAILABLE' }
          })
        }
        return route.fulfill({
          headers: { 'content-disposition': 'attachment; filename="certification-dashboard.json"' },
          json: snapshot
        })
      })
      await page.route('**/api/projects/management/', (route) => route.fulfill({ json: [] }))
      await page.goto('/app/projects')
      await page.getByRole('main').getByText('Dashboard', { exact: true }).click()
      await expect(page.getByRole('button', { name: 'Download executable' })).toBeVisible()
      const button = page.getByRole('button', { name: 'Download dashboard JSON' })
      await button.click()
      await expect(button).toBeDisabled()
      releaseRequest()
      const error = page.getByRole('alert').filter({ hasText: 'Özet hazırlanamadı.' })
      await expect(error).toBeVisible()
      await expect(button).toBeEnabled()
      const finished = page.waitForEvent('download')
      await button.click()
      const download = await finished
      expect(download.suggestedFilename()).toBe('certification-dashboard.json')
      expect(JSON.parse(await readFile(await download.path(), 'utf8'))).toEqual(snapshot)
      await expect(error).toHaveCount(0)
    })

    test(`dashboard executable download in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 850 })
      await routeShellApi(page, theme)
      const databasePath = String.raw`\\files\Certification\okuma.sqlite3`
      let requests = 0
      await page.route(
        '**/api/projects/aesa/compliance-documents/dashboard/executable/',
        (route) => {
          expect(route.request().method()).toBe('POST')
          expect(route.request().postDataJSON()).toEqual({ database_path: databasePath })
          requests += 1
          return requests === 1
            ? route.fulfill({
                status: 503,
                json: { detail: 'Paket hazır değil.', code: 'DASHBOARD_EXECUTABLE_UNAVAILABLE' }
              })
            : route.fulfill({
                contentType: 'application/octet-stream',
                body: Buffer.from('mock binary')
              })
        }
      )
      await page.route('**/api/projects/management/', (route) => route.fulfill({ json: [] }))
      await page.goto('/app/projects')
      await page.getByRole('main').getByText('Dashboard', { exact: true }).click()
      const open = page.getByRole('button', { name: 'Download executable' })
      await open.click()
      const dialog = page.getByRole('dialog')
      await expect(dialog.getByText(/includes available type certificate PDFs/)).toBeVisible()
      const input = dialog.getByLabel('Windows path to the SQLite file')
      const submit = dialog.getByRole('button', { name: 'Download EXE' })
      await expect(submit).toBeDisabled()
      await input.fill(databasePath)
      await submit.click()
      await expect(dialog.getByRole('alert')).toContainText('Paket hazır değil.')
      const finished = page.waitForEvent('download')
      await submit.click()
      expect((await finished).suggestedFilename()).toBe('CertificationDashboard.exe')
      await expect(dialog).toHaveCount(0)
      await open.click()
      await expect(input).toHaveValue('')
    })
  }
}

test('language preference, system theme and reduced motion update the active shell', async ({
  page
}) => {
  await routeShellApi(page, 'light')
  let prefs = { theme: 'system', language: 'en', has_particles: true }
  await page.route('**/api/users/preferences/', (route) => {
    if (route.request().method() !== 'GET') prefs = { ...prefs, ...route.request().postDataJSON() }
    return route.fulfill({ json: prefs })
  })
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' })
  await page.goto('/app/settings')
  await expect(page.getByRole('button', { name: 'Quick command' })).toBeVisible()
  await expect(page.locator('.particle-background')).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.locator('.particle-background')).toBeHidden()
  const releaseHistory = page.getByRole('button', { name: 'Release note history' })
  await expect(releaseHistory).toBeVisible()
  expect(
    await releaseHistory.evaluate((el) =>
      Boolean(
        document.getElementById('account-security')!.compareDocumentPosition(el) &
        Node.DOCUMENT_POSITION_FOLLOWING
      )
    )
  ).toBe(true)
  await page.locator('.language-select').click()
  await page.locator('.n-base-select-option').filter({ hasText: 'Türkçe' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'tr')
  await expect(page.getByRole('heading', { name: 'Ayarlar', exact: true })).toBeVisible()
  await expect(
    page.getByRole('navigation', { name: 'Ana menü' }).getByText('İşlerim', { exact: true })
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Profili kaydet' })).toBeVisible()
  expect(prefs.language).toBe('tr')
  await page.reload()
  await expect(page.getByRole('button', { name: 'Hızlı komut' })).toBeVisible()
  await page.locator('.language-select').click()
  await page.locator('.n-base-select-option').filter({ hasText: 'English' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.getByRole('button', { name: 'Save profile' })).toBeVisible()
  expect(prefs.language).toBe('en')
  await page.locator('.language-select').click()
  await page.locator('.n-base-select-option').filter({ hasText: 'Türkçe' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'tr')
  await page.goto('/app/compdocs/aesa')
  await expect(page.getByRole('link', { name: 'Proje panosu' })).toBeVisible()
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
})

test('sidebar brand replaces Home and follows the same collapse transition as the menu', async ({
  page
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await routeShellApi(page, 'dark')
  await page.goto('/app/teamcenter')
  const brand = page.getByRole('link', { name: 'AW Center', exact: true })
  const label = brand.getByText('AW Center', { exact: true })
  const logo = brand.locator('img')
  const brandRow = brand.locator('.n-menu-item-content')
  const nav = page.getByRole('navigation', { name: 'Main navigation' })
  const menuRow = nav.locator('.n-menu-item-content').first()
  const toggle = page.locator('.n-layout-toggle-button')

  await expect(brand).toHaveAttribute('href', '/app/home')
  await expect(nav.getByRole('menuitem', { name: 'Home', exact: true })).toHaveCount(0)
  await expect(label).toHaveCSS('opacity', '1')
  for (const property of [
    'transition-property',
    'transition-duration',
    'transition-timing-function'
  ]) {
    await expect(brandRow).toHaveCSS(
      property,
      await menuRow.evaluate((el, name) => getComputedStyle(el).getPropertyValue(name), property)
    )
  }
  await brand.hover()
  const menuInsets = await menuRow.evaluate((el) => {
    const highlight = getComputedStyle(el, '::before')
    return [highlight.left, highlight.right]
  })
  expect(
    await brandRow.evaluate((el) => {
      const highlight = getComputedStyle(el, '::before')
      return [highlight.left, highlight.right]
    })
  ).toEqual(menuInsets)
  await expect
    .poll(() => brandRow.evaluate((el) => getComputedStyle(el, '::before').backgroundColor))
    .not.toBe('rgba(0, 0, 0, 0)')
  const labelBox = (await label.boundingBox())!
  await page.mouse.click(labelBox.x + 20, labelBox.y + labelBox.height / 2)
  await expect(page).toHaveURL('/app/home')
  await expect(brand).toHaveAttribute('aria-current', 'page')
  await expect(brandRow).toHaveClass(/n-menu-item-content--selected/)
  await page.goBack()
  await expect(page).toHaveURL('/app/teamcenter')

  await toggle.click()
  await expect(label).toHaveCSS('opacity', '0')
  await expect(brandRow).toHaveCSS('padding-left', '21px')
  await expect(menuRow).toHaveCSS('padding-left', '21px')
  const logoBox = (await logo.boundingBox())!
  await page.mouse.click(logoBox.x + logoBox.width / 2, logoBox.y + logoBox.height / 2)
  await expect(page).toHaveURL('/app/home')
  await page.goBack()
  await expect(label).toHaveCSS('opacity', '0')
  await brand.press('Enter')
  await expect(page).toHaveURL('/app/home')

  await toggle.click()
  await expect(label).toHaveCSS('opacity', '1')
  await expect(brandRow).toHaveCSS('padding-left', '16px')
  await expect(menuRow).toHaveCSS('padding-left', '16px')
})

test('sidebar exposes right-hand hints and keeps admin tools separate', async ({
  page
}, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 1080 })
  await routeShellApi(page, 'light', true)
  await page.goto('/app/teamcenter')
  const nav = page.getByRole('navigation', { name: 'Main navigation' })
  const lookup = nav.getByText('Revision Lookup', { exact: true })
  await lookup.hover()
  const tip = page.getByText('Check one or more documents in DocProof and Teamcenter.')
  await expect(tip).toBeVisible()
  const bounds = await nav.boundingBox()
  expect((await tip.boundingBox())!.x).toBeGreaterThanOrEqual(bounds!.x + bounds!.width)
  await page.screenshot({ path: testInfo.outputPath('navigation.png'), animations: 'disabled' })
  await nav.getByText('DOORS Tools').click()
  const unavailable = nav
    .locator('[aria-disabled="true"]')
    .filter({ hasText: 'DOORS Agent' })
    .first()
  await expect(unavailable).toContainText('Coming soon')
  await unavailable.hover()
  await expect(
    page.getByText('Coming soon · Module quality checks with AI assistance.')
  ).toBeVisible()
  await page.mouse.move(400, 200)
  await unavailable.focus()
  await expect(
    page.getByText('Coming soon · Module quality checks with AI assistance.')
  ).toBeVisible()
  await unavailable.press('Escape')
  await expect(
    page.getByText('Coming soon · Module quality checks with AI assistance.')
  ).toBeHidden()
  await unavailable.press('Enter')
  await expect(page).toHaveURL(/\/teamcenter$/)
  await nav.getByText('Administration').click()
  await expect(nav.getByText('Project Reports')).toBeVisible()
  await expect(nav.getByText('JIRA Documents')).toBeVisible()
  await expect(nav.getByText('My Connections')).toBeVisible()
  await expect
    .poll(() =>
      nav
        .locator('.n-menu-item-content-header:visible')
        .evaluateAll((nodes) =>
          nodes
            .filter((node) => node.scrollWidth > node.clientWidth + 1)
            .map((node) => node.textContent)
        )
    )
    .toEqual([])
  await nav.getByText('Compliance Docs', { exact: true }).click()
  await expect(page).toHaveURL(/\/compdocs\/home\?view=documents$/)
  await page.locator('.project-card').filter({ hasText: 'MMU' }).click()
  await expect(page).toHaveURL(/\/compdocs\/mmu/)
  await nav.getByText('My Connections').click()
  await expect(page).toHaveURL(/\/app\/integrations$/)
  await expect(page.getByRole('heading', { name: 'My Connections' })).toBeVisible()
  await expect(page.getByText('Integration Hub', { exact: true })).toBeVisible()
  await page.goto('/app/doors/agent')
  await expect(page).toHaveURL(/\/app\/home$/)
})

async function routeShellApi(
  page: Page,
  theme: 'light' | 'dark',
  allComplianceProjects = false,
  superuser = true
): Promise<void> {
  await page.context().route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.fallback()
    if (path === '/api/session/') {
      return route.fulfill({
        json: {
          state: 'authenticated',
          user: {
            id: 7,
            username: 'command-operator',
            email: 'command@example.test',
            first_name: 'Command',
            last_name: 'Operator',
            is_active: true,
            is_staff: true,
            is_superuser: superuser,
            permissions: [],
            group_details: []
          }
        }
      })
    }
    if (path === '/api/users/preferences/') {
      return route.fulfill({ json: { theme, has_particles: false } })
    }
    if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    if (path === '/api/projects/') {
      return route.fulfill({
        json: allComplianceProjects
          ? complianceProjects()
          : [
              {
                slug: 'aesa',
                name: 'AESA',
                selection: { order: 14, label: 'AESA', group: { key: 'ozgur', label: 'Özgür' } },
                capabilities: ['certification', 'office', 'doors', 'jira'],
                roles: { compliance: 'viewer', organization: 'viewer', jira: 'viewer' }
              }
            ]
      })
    }
    if (/^\/api\/projects\/items\/[^/]+\/artwork\/$/.test(path)) {
      return route.fulfill({
        body: Buffer.from(projectImageBase64, 'base64'),
        contentType: 'image/webp'
      })
    }
    const complianceProject = /^\/api\/projects\/([^/]+)\/compliance-documents\//.exec(path)?.[1]
    if (complianceProject && path.endsWith('/compliance-documents/dashboard/')) {
      return route.fulfill({ json: dashboardSummary(complianceProject) })
    }
    if (complianceProject && path.endsWith('/compliance-documents/dashboard/risks/')) {
      return route.fulfill({
        json: dashboardRiskPage(dashboardSummary(complianceProject).risk.priorities)
      })
    }
    if (complianceProject && path.endsWith('/compliance-documents/fields/')) {
      return route.fulfill({ json: { schema_version: 5, project: complianceProject, fields: [] } })
    }
    if (path === '/api/attention/') {
      return route.fulfill({
        json: { items: [], summary: { total: 0, critical: 0, warning: 0 } }
      })
    }
    if (path === '/api/integrations/') return route.fulfill({ json: { integrations: [] } })
    if (path === '/api/integrations/jira/session/') {
      return route.fulfill({ json: { state: 'disconnected', expires_at: null } })
    }
    return route.fulfill({ json: { count: 0, results: [], next: null, previous: null } })
  })
}

function complianceProjects() {
  const groups = [
    ['mmu', 'MMU', []],
    [
      'hurjet',
      'Hürjet',
      [
        ['hrj', 'HRJ'],
        ['hsp', 'HSP'],
        ['navy', 'Navy']
      ]
    ],
    [
      'hurkus',
      'Hürkuş-2',
      [
        ['hurkus_2_tc', 'TC'],
        ['hyeu', 'HYEU']
      ]
    ],
    [
      'gokbey_sivil',
      'Gökbey Sivil',
      [
        ['gokbey_sivil', 'TC'],
        ['gokbey_sivil_mc_hems', 'MC HEMS']
      ]
    ],
    [
      'gokbey_jandarma',
      'Gökbey Jandarma',
      [
        ['gokbey_jandarma', 'TC'],
        ['gokbey_jandarma_mc_tei', 'MC TEI']
      ]
    ],
    ['ogm_sah_10_ton_gmh', 'OGM SAH / 10 TON GMH', []],
    [
      'ozgur',
      'Özgür',
      [
        ['blok30', 'Blok 30'],
        ['blok4050', 'Blok 40/50'],
        ['hys', 'HYS'],
        ['aesa', 'AESA']
      ]
    ],
    [
      'havasoj',
      'Havasoj',
      [
        ['havasoj_stc1', 'STC1'],
        ['havasoj_stc2', 'STC2']
      ]
    ],
    ['bkm', 'BKM', []]
  ] as const
  let order = 0
  return groups.flatMap(([key, title, members]) => {
    const group = members.length ? { key, label: title } : null
    return (members.length ? members : ([[key, title]] as const)).map(([slug, label]) => ({
      slug,
      name: label === 'TC' ? `${title} TC` : label,
      selection: {
        order: order++,
        label,
        group,
        artwork: key === 'mmu' ? undefined : projectImageKey
      },
      capabilities: ['certification', 'office', 'doors'],
      roles: { compliance: 'viewer', organization: 'viewer', jira: null }
    }))
  })
}

test('the two Gökbey cards navigate to distinct TC projects', async ({ page }) => {
  await routeShellApi(page, 'light', true)
  for (const [slug, group] of [
    ['gokbey_jandarma', 'Gökbey Jandarma'],
    ['gokbey_sivil', 'Gökbey Sivil']
  ]) {
    await page.goto('/app/compdocs/home')
    await page.getByRole('button', { name: group, exact: true }).click()
    const tc = page
      .getByRole('dialog', { name: group })
      .getByRole('link', { name: 'TC', exact: true })
    await tc.click()
    await expect(page).toHaveURL('/app/compdocs/' + slug + '/dashboard')
    expect(page.context().pages()).toHaveLength(1)
  }
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`project inventory refreshes open details in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 850 })
      await routeShellApi(page, theme, false, true)
      let requests = 0
      let catalogRefreshes = 0
      let refreshCompleted = false
      let catalogReadBeforeRefresh = false
      await page.route('**/api/projects/', (route) => {
        catalogRefreshes++
        if (requests > 1 && !refreshCompleted) catalogReadBeforeRefresh = true
        return route.fallback()
      })
      let finishRefresh!: () => void
      const pendingRefresh = new Promise<void>((resolve) => {
        finishRefresh = resolve
      })
      const availableConfiguration = {
        jira_component: { status: 'configured', value: 'Example Component' },
        aliases: { status: 'missing' },
        dcc_label: { status: 'configured' },
        dcc_template_name: { status: 'invalid' },
        mail_template_name: { status: 'missing' }
      }
      await page.route('**/api/projects/overview/', async (route) => {
        requests++
        expect(route.request().method()).toBe('GET')
        const refreshing = requests > 1
        if (refreshing) {
          await pendingRefresh
          refreshCompleted = true
        }
        return route.fulfill({
          json: [
            {
              name: 'Örnek proje',
              slug: 'ornek',
              enabled: true,
              capabilities: ['jira'],
              roles: { jira: 'publisher', organization: null, compliance: null },
              configuration: refreshing
                ? availableConfiguration
                : Object.fromEntries(
                    Object.keys(availableConfiguration).map((key) => [key, { status: 'missing' }])
                  )
            }
          ]
        })
      })
      await page.goto('/app/projects')
      await page.getByText('Overview', { exact: true }).click()
      await page.getByText('Örnek proje', { exact: true }).click()
      const component = page.getByText('JIRA component', { exact: true })
      await expect(component.locator('xpath=following-sibling::dd[1]')).toHaveText('Not configured')
      const refresh = page.getByRole('button', { name: 'Refresh', exact: true })
      const previousCatalogRequests = catalogRefreshes
      await refresh.click()
      try {
        await expect(refresh).toBeDisabled()
        await expect(component).toBeVisible()
      } finally {
        finishRefresh()
      }
      await expect(component.locator('xpath=following-sibling::dd[1]')).toHaveText(
        'Example Component'
      )
      await expect(
        page.getByText('DCC label', { exact: true }).locator('xpath=following-sibling::dd[1]')
      ).toHaveText('Configured')
      await expect(page.getByText('Invalid', { exact: true })).toBeVisible()
      await expect(page.getByRole('button', { name: 'New project' })).toHaveCount(0)
      await expect(refresh).toBeEnabled()
      expect(requests).toBe(2)
      expect(catalogRefreshes).toBe(previousCatalogRequests + 1)
      expect(catalogReadBeforeRefresh).toBe(false)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width + 1
      )
    })
  }
}

test('a single project opens immediately and explicit project selection stays open', async ({
  page
}) => {
  await routeShellApi(page, 'light')
  await page.goto('/app/compdocs/home')
  await expect(page).toHaveURL('/app/compdocs/aesa/dashboard')
  await page.getByRole('link', { name: 'Proje seçimi' }).click()
  const project = page.getByRole('link', { name: 'Özgür · AESA', exact: true })
  await expect(project).toBeVisible()
  await expect(page).toHaveURL('/app/compdocs/home?picker=1')
  await project.click()
  await expect(page).toHaveURL('/app/compdocs/aesa/dashboard')
  await expect(page.getByRole('dialog', { name: 'Özgür' })).toHaveCount(0)
})

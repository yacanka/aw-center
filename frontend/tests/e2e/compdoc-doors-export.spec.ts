import { expect, test, type Page } from '@playwright/test'

const project = 'export-demo'
const modulePath = '/Export Demo/Compliance'
const counts = { unchanged: 1, update: 1, remove: 1, create: 1, protected: 1, conflict: 0 }

async function openRegister(
  page: Page,
  theme: 'dark' | 'light',
  allowed = true,
  available = true,
  editable = true,
  reason?: 'target' | 'worker'
) {
  const submissions: { action: string; body: unknown; idempotency: string }[] = []
  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    let data: unknown = { count: 0, results: [], next: null, previous: null }
    if (path === '/api/session/')
      data = { state: 'authenticated', user: { id: 1, username: 'exporter', is_active: true } }
    else if (path === '/api/users/preferences/') data = { theme, has_particles: false }
    else if (path === '/api/projects/')
      data = [
        {
          slug: project,
          name: 'Export Demo',
          capabilities: ['certification', 'office', 'doors'],
          roles: { compliance: 'editor', jira: null, organization: null }
        }
      ]
    else if (path.endsWith('/compliance-documents/fields/'))
      data = {
        schema_version: 5,
        project,
        fields: [{ key: 'document_name', label: 'Document name', required: true, read_only: false }]
      }
    else if (path.endsWith('/compliance-documents/statuses/')) data = []
    else if (path.endsWith('/exports/doors/availability/'))
      data = {
        allowed,
        available,
        default_module_path: '/Export Demo/Default',
        module_path_editable: editable,
        unavailable_reason: reason
      }
    else if (path.endsWith('/imports/doors/settings/'))
      data = {
        module_path: '/Export Demo/Other',
        default_module_path: '/Export Demo/Default',
        module_path_editable: editable
      }
    else if (path.endsWith('/compliance-documents/export/'))
      return route.fulfill({
        body: 'Workbook',
        contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
      })
    else if (path.endsWith('/exports/doors/preview/') || path.endsWith('/exports/doors/apply/')) {
      const action = path.endsWith('/preview/') ? 'preview' : 'apply'
      submissions.push({
        action,
        body: request.postDataJSON(),
        idempotency: request.headers()['idempotency-key'] ?? ''
      })
      data = {
        id: action,
        progress: 0,
        status: 'queued',
        download_url: null
      }
    } else if (path === '/api/jobs/preview/' || path === '/api/jobs/apply/') {
      const action = path.endsWith('/preview/') ? 'preview' : 'apply'
      data = {
        id: action,
        progress: 100,
        status: 'succeeded',
        download_url: `/api/jobs/${action}/download/`
      }
    } else if (path === '/api/jobs/preview/download/')
      data = {
        type: 'compliance_doors_export_preview',
        module_path: modulePath,
        create_module: false,
        counts,
        can_apply: true,
        rows: [
          {
            action: 'update',
            document: 'DOC-001',
            object_number: 21,
            changes: [{ field: 'Target Date', before: '2026-04-01', after: '2026-05-01' }]
          },
          { action: 'remove', document: 'DOC-002', object_number: 22 },
          { action: 'protected', document: 'Maintained separately', object_number: 23 }
        ]
      }
    else if (path === '/api/jobs/apply/download/')
      data = { type: 'compliance_doors_export_result', module_path: modulePath, counts }
    else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    return route.fulfill({ json: data })
  })
  await page.goto(`/app/compdocs/${project}`)
  return submissions
}

for (const { theme, width } of [
  { theme: 'light', width: 1440 },
  { theme: 'dark', width: 1440 },
  { theme: 'light', width: 390 },
  { theme: 'dark', width: 390 }
] as const) {
  test(`reviews and applies a DOORS export in ${theme} at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    const submissions = await openRegister(page, theme)
    const exportButton = page.getByRole('button', { name: 'Export', exact: true })
    await exportButton.click()
    const menu = page.getByRole('menu', { name: 'Export', exact: true })
    await expect(menu.getByRole('menuitem')).toHaveText(['Export Excel', 'Export DOORS'])
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    expect((await menu.boundingBox())!.width).toBeLessThan(260)
    expect((await menu.getByRole('menuitem').first().boundingBox())!.height).toBeLessThan(48)
    await page.screenshot({
      path: `test-results/export-menu-${theme}-${width}.png`,
      animations: 'disabled'
    })
    await exportButton.press('Tab')
    await expect(menu).toBeHidden()
    await exportButton.click()
    const download = page.waitForEvent('download')
    await menu.getByRole('menuitem', { name: 'Export Excel' }).click()
    expect((await download).suggestedFilename()).toMatch(/\.xlsx$/)
    await exportButton.click()
    await menu.getByRole('menuitem', { name: 'Export DOORS' }).click()
    await expect(page.getByPlaceholder('/Project/Folder/Module')).toHaveValue(
      '/Export Demo/Default'
    )
    await page.getByPlaceholder('/Project/Folder/Module').fill(modulePath)
    await page.getByRole('button', { name: 'Preview export' }).click()
    await expect(
      page.getByRole('status').filter({ hasText: 'Preparing DOORS preview…' })
    ).toBeVisible()
    await expect(page.getByText('Unchanged · 1')).toBeVisible()
    await expect(page.getByText('DOC-002')).toBeVisible()
    await expect(page.getByText('Maintained separately')).toBeVisible()
    await expect(page.getByText(/01\.04\.2026.*01\.05\.2026/)).toBeAttached()
    const apply = page.getByRole('button', { name: 'Apply to DOORS' })
    await expect(apply).toBeDisabled()
    await page.screenshot({
      path: `test-results/doors-review-${theme}-${width}.png`,
      animations: 'disabled'
    })
    await page
      .getByRole('checkbox', { name: 'I reviewed and approve the removals shown above.' })
      .check()
    await apply.click()
    await expect(
      page.getByRole('status').filter({ hasText: 'Applying changes to DOORS…' })
    ).toBeVisible()
    await expect(page.getByText('DOORS export completed')).toBeVisible()
    await expect(page.locator('.export-summary .n-statistic')).toHaveCount(6)
    await page.screenshot({
      path: `test-results/doors-result-${theme}-${width}.png`,
      animations: 'disabled'
    })
    expect(submissions.map(({ action, body }) => ({ action, body }))).toEqual([
      { action: 'preview', body: { module_path: modulePath } },
      { action: 'apply', body: { preview_job_id: 'preview' } }
    ])
    expect(submissions.every(({ idempotency }) => Boolean(idempotency))).toBe(true)
    expect(errors).toEqual([])
  })
}

test('locks the project default for both DOORS transfers', async ({ page }) => {
  const submissions = await openRegister(page, 'dark', true, true, false)
  const input = page.getByPlaceholder('/Project/Folder/Module')
  await page.getByRole('button', { name: 'Import', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Import DOORS' }).click()
  await expect(input).toHaveValue('/Export Demo/Default')
  await expect(input).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Load module fields' })).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(input).toHaveCount(0)
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Export DOORS' }).click()
  await expect(input).toHaveValue('/Export Demo/Default')
  await expect(input).toBeDisabled()
  await page.getByRole('button', { name: 'Preview export' }).click()
  await expect.poll(() => submissions[0]?.body).toEqual({ module_path: '/Export Demo/Default' })
})

for (const reason of ['target', 'worker'] as const) {
  test('explains the unavailable DOORS ' + reason, async ({ page }) => {
    await openRegister(page, 'light', true, false, true, reason)
    await page.getByRole('button', { name: 'Export', exact: true }).click()
    await page.getByRole('menuitem', { name: 'Export DOORS' }).click()
    await expect(
      page.getByText(reason === 'target' ? /approve its export folder/ : /worker is unavailable/)
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'Preview export' })).toBeDisabled()
  })
}

test('keeps the Excel export action available without DOORS permission', async ({ page }) => {
  await openRegister(page, 'light', false)
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  await expect(page.getByRole('menu', { name: 'Export' }).getByRole('menuitem')).toHaveText([
    'Export Excel'
  ])
})

test('explains what is required when DOORS cannot be used for the project', async ({ page }) => {
  const submissions = await openRegister(page, 'light', true, false)
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Export DOORS' }).click()
  await page.getByPlaceholder('/Project/Folder/Module').fill(modulePath)
  await expect(
    page.getByText('DOORS export requires an approved destination and an available worker.')
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Preview export' })).toBeDisabled()
  expect(submissions).toEqual([])
})

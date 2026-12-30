import { expect, test } from '@playwright/test'

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`quality checks across scopes, export and document navigation in ${theme} at ${width}px`, async ({
    page
  }) => {
    const requests: unknown[] = []
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize({ width, height: 900 })
    const document = {
      id: 'sample-doc',
      document_name: 'Control report',
      document_no: 'D-55',
      version: 1,
      status: 'unknown'
    }
    const finding = {
      document_id: document.id,
      document_name: document.document_name,
      document_no: document.document_no,
      panel: 'Control, Systems',
      ata: '10-00, 25-00'
    }
    await page.route('**/api/**', async (route) => {
      const path = new URL(route.request().url()).pathname
      let json: unknown = { count: 0, results: [], next: null, previous: null }
      if (path === '/api/session/')
        json = { state: 'authenticated', user: { id: 1, username: 'reader', is_active: true } }
      else if (path === '/api/users/preferences/')
        json = { theme, has_particles: false, language: 'en' }
      else if (path === '/api/projects/')
        json = [
          {
            slug: 'sample',
            name: 'Sample',
            capabilities: ['certification', 'office', 'doors'],
            roles: { compliance: 'viewer', jira: null, organization: null }
          }
        ]
      else if (path.endsWith('/fields/'))
        json = {
          schema_version: 5,
          project: 'sample',
          fields: [
            {
              key: 'document_name',
              label: 'Document',
              read_only: false,
              required: true,
              sortable: true,
              filter_kind: 'text',
              choices: []
            }
          ]
        }
      else if (path.endsWith('/statuses/')) json = []
      else if (path.endsWith('/compliance-documents/'))
        json = { count: 1, results: [document], next: null, previous: null }
      else if (path.endsWith('/quality/check/')) {
        requests.push(route.request().postDataJSON())
        json = {
          checked: 1,
          affected: 1,
          results: ['unknown_status', 'missing_target', 'unchecked_moc'].map((rule) => ({
            ...finding,
            rule
          }))
        }
      } else if (path.endsWith('/quality/export/')) {
        requests.push(route.request().postDataJSON())
        return route.fulfill({
          body: 'Workbook',
          contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        })
      } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
      await route.fulfill({ json })
    })
    await page.goto('/app/compdocs/sample?dashboard_cat=')
    await page.getByRole('checkbox', { name: 'Select for quality check · Control report' }).click()
    await expect(page.getByRole('button', { name: 'Check Issues' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Check Quality' }).click()
    const modal = page.locator('.compdoc-quality')
    await expect(modal.getByText('Warning · 2')).toBeVisible()
    await expect(modal.getByText('Unable to check · 1')).toBeVisible()
    expect(requests).toEqual([{ scope: 'project' }])
    await modal.getByLabel('Scope').click()
    await page.locator('.n-base-select-menu').getByText('Filtered documents').click()
    await expect
      .poll(() => requests.at(-1))
      .toEqual({ scope: 'filtered', filters: { dashboard_cat: '' } })
    await modal.getByLabel('Scope').click()
    await page.locator('.n-base-select-menu').getByText('Selected documents · 1').click()
    await expect.poll(() => requests.at(-1)).toEqual({ scope: 'selected', ids: ['sample-doc'] })
    await modal.getByRole('button', { name: 'Recheck' }).click()
    await expect.poll(() => requests.length).toBe(4)
    const download = page.waitForEvent('download')
    await modal.getByRole('button', { name: 'Export Excel' }).click()
    expect((await download).suggestedFilename()).toBe('sample Quality.xlsx')
    expect(requests[4]).toEqual(requests[3])
    await modal.getByRole('button', { name: /Q09/ }).click()
    await expect(modal.getByRole('button', { name: 'Control report' })).toHaveCount(1)
    expect(await modal.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
    await modal.getByRole('button', { name: 'Control report' }).click()
    await expect(page.getByText('Overview', { exact: true }).first()).toBeVisible()
    expect(errors).toEqual([])
  })
}

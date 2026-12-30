import { expect, test } from '@playwright/test'

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`Teamcenter search, comparison and linked documents (${theme})`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const pages: number[] = []
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    const hit = {
      uid: 'R1',
      type: 'ItemRevision',
      name: 'Assembly',
      revision: 'A',
      released_at: '2026-10-25T23:05:00-04:00',
      statuses: ['Released'],
      cells: { Revision: 'A' }
    }
    await page.route('**/api/**', async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
      let json: unknown = {}
      if (path === '/api/session/')
        json = {
          state: 'authenticated',
          user: {
            id: 7,
            username: 'reader',
            is_staff: true,
            is_superuser: false,
            permissions: [],
            preferences: { theme, has_particles: false }
          }
        }
      if (path === '/api/users/preferences/') json = { theme, has_particles: false }
      if (path === '/api/projects/') json = []
      if (path.endsWith('teamcenter/connection/'))
        json = { configured: true, can_connect: true, state: 'connected', version: 1 }
      if (path.endsWith('teamcenter/status/'))
        json = {
          configured: true,
          dataset_downloads: true,
          auth_mode: 'cookie',
          service_root: 'RestServices',
          tls_verification_enabled: true
        }
      if (path.endsWith('teamcenter/probe/'))
        json = { connected: true, server_version: 'V2506.0.1' }
      if (path.endsWith('teamcenter/search/')) {
        const { start, text } = request.postDataJSON()
        expect(text).toBe('Assembly')
        pages.push(start)
        json = {
          results: start ? [{ ...hit, uid: 'R2', revision: 'B' }] : [hit],
          start,
          total: 2,
          next_start: start ? null : 1
        }
      }
      if (path.endsWith('objects/compare/')) {
        expect(request.postDataJSON().objects.map((obj: { uid: string }) => obj.uid)).toEqual([
          'R1',
          'R2'
        ])
        json = { rows: [{ property: 'object_name', left: ['A'], right: ['B'], changed: true }] }
      }
      if (path.endsWith('objects/workflow-status/')) {
        expect(request.postDataJSON()).toEqual({ uid: 'R1', type: 'ItemRevision' })
        json = { stages: [{ uid: 'P', label: 'Final review' }], release_statuses: [] }
      }
      if (path.endsWith('datasets/download/')) {
        expect(request.postDataJSON()).toEqual({
          dataset: { uid: 'D1', type: 'Dataset' },
          file_uid: 'F1'
        })
        return route.fulfill({
          contentType: 'application/octet-stream',
          headers: { 'Content-Disposition': "attachment; filename*=utf-8''%C3%96rnek.pdf" },
          body: 'example'
        })
      }
      if (path.endsWith('objects/related/') && request.postDataJSON().relation === 'ref_list') {
        expect(request.postDataJSON().object.uid).toBe('D1')
        json = {
          results: [{ ...hit, uid: 'F1', type: 'ImanFile' }],
          start: 0,
          total: 1,
          next_start: null
        }
      } else if (path.endsWith('objects/related/')) {
        expect(request.postDataJSON()).toEqual({
          object: { uid: 'R1', type: 'ItemRevision' },
          relation: 'IMAN_specification',
          start: 0
        })
        json = {
          results: [{ ...hit, uid: 'D1', type: 'Dataset' }],
          start: 0,
          total: 1,
          next_start: null
        }
      }
      return route.fulfill({ json })
    })
    await page.goto('/app/developer/teamcenter')
    const button = (name: string) => page.getByRole('button', { name, exact: true })
    await button('Verify connection').click()
    await expect(page.getByText('Teamcenter server version V2506.0.1')).toBeVisible()
    const queue = button('Queue property update')
    await expect(queue).toBeVisible()
    await expect(queue).toBeDisabled()
    const updates = page.getByLabel('Validated updates JSON')
    await expect(updates).toHaveValue('')
    const update = { object: { uid: 'R1' }, properties: { object_name: ['New'] } }
    await updates.fill(JSON.stringify({ updates: [update, update] }))
    await expect(page.getByText(/repeats UID R1/)).toBeVisible()
    await expect(queue).toBeDisabled()
    await updates.fill(JSON.stringify({ updates: [update] }))
    await expect(queue).toBeEnabled()
    await updates.fill('')
    await page.getByLabel('Full-text search', { exact: true }).fill('Assembly')
    await button('Search Teamcenter').click()
    await expect(page.getByText('26.10.2026 06:05')).toBeVisible()
    await button('R1').click()
    await button('Next').click()
    await button('Use as B').click()
    await button('Previous').click()
    await expect(button('R1')).toBeVisible()
    expect(pages).toEqual([0, 1, 0])
    await button('Compare').click()
    await expect(page.getByText('Changed', { exact: true })).toBeVisible()
    await button('Workflow status').click()
    await expect(page.getByText('Final review')).toBeVisible()
    await button('Show linked objects').click()
    await expect(button('D1')).toBeVisible()
    await button('D1').click()
    await page.locator('.n-select').filter({ hasText: 'Specifications' }).click()
    await page.getByText('Dataset files', { exact: true }).click()
    await button('Show linked objects').click()
    await expect(button('F1')).toBeVisible()
    const download = page.waitForEvent('download')
    await button('Download').click()
    expect((await download).suggestedFilename()).toBe('Örnek.pdf')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width + 1
    )
    expect(errors).toEqual([])
  })
}

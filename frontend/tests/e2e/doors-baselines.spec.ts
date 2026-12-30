import { expect, test } from '@playwright/test'

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`Compare two DOORS baselines (${theme})`, async ({ page }) => {
    await page.setViewportSize({ width, height: 940 })
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    const module_path = '/Project/Module'
    const inputs: Record<string, object> = {}
    const keys = new Set<string>()
    await page.route('**/api/**', async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/api/session/')
        return route.fulfill({
          json: {
            state: 'authenticated',
            user: {
              id: 7,
              username: 'test',
              is_active: true,
              is_staff: true,
              is_superuser: true,
              permissions: [],
              preferences: { theme, has_particles: false }
            }
          }
        })
      if (path === '/api/users/preferences/')
        return route.fulfill({ json: { theme, has_particles: false } })
      if (path === '/api/projects/') return route.fulfill({ json: [] })
      if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
      if (path.endsWith('/doors/status/'))
        return route.fulfill({ json: { available: true, configured: true, active_workers: 1 } })
      if (path.endsWith('/baseline-list-jobs/') || path.endsWith('/baseline-compare-jobs/')) {
        const id = path.endsWith('list-jobs/') ? 'list' : 'compare'
        inputs[id] = request.postDataJSON()
        const key = request.headers()['idempotency-key']
        expect(key).toBeTruthy()
        keys.add(key)
        return route.fulfill({
          json: {
            id,
            kind: 'doors.run_dxl',
            title: 'DOORS',
            progress: 100,
            status: 'succeeded',
            attempt: 1,
            max_attempts: 1,
            download_url: '/api/jobs/' + id + '/download/'
          }
        })
      }
      if (path.endsWith('/download/')) {
        const list = path.includes('/list/')
        const common = {
          schema_version: 1,
          module_path,
          operation_result: {
            schema_version: 1,
            operation: list ? 'list_baselines' : 'compare_baselines',
            input: list ? inputs.list : inputs.compare,
            outcome: 'success',
            code: list ? 'LIST_BASELINES_DONE' : 'COMPARE_BASELINES_DONE'
          }
        }
        if (list)
          return route.fulfill({
            json: {
              ...common,
              type: 'doors_baselines',
              count: 2,
              results: ['1.0', '2.0(A)'].map((version) => ({ version, created_at: null }))
            }
          })
        return route.fulfill({
          json: {
            ...common,
            type: 'doors_baseline_comparison',
            from_baseline: '1.0',
            to_baseline: '2.0(A)',
            complete: true,
            attributes: ['Object Heading', 'Object Text'],
            summary: { before: 2, after: 3, changed: 1, deleted: 0, added: 1, unchanged: 1 },
            changed: [
              {
                absolute_number: 10,
                fields: {
                  'Object Text': { before: 'Previous requirement', after: 'Revised requirement' }
                }
              }
            ],
            deleted: [],
            added: [
              {
                absolute_number: 11,
                attributes: { 'Object Text': 'New requirement', 'Object Heading': null }
              }
            ]
          }
        })
      }
      return route.fulfill({ json: { results: [], count: 0, next: null } })
    })
    await page.goto('/app/developer/doors')
    const button = (name: string) => page.getByRole('button', { name, exact: true })
    await page.getByPlaceholder('/Project/Folder/Module').fill(module_path)
    await button('List baselines').click()
    await expect(page.getByText('2 baselines · ' + module_path)).toBeVisible()
    const select = async (name: string, value: string) => {
      await page.locator('.n-form-item').filter({ hasText: name }).locator('.n-select').click()
      await page.locator('.n-base-select-option:visible').filter({ hasText: value }).click()
      await expect(page.locator('.n-base-select-option:visible')).toHaveCount(0)
    }
    await select('From baseline', '1.0')
    await select('To baseline', '1.0')
    await expect(button('Compare baselines')).toBeDisabled()
    await select('To baseline', '2.0(A)')
    await button('Compare baselines').click()
    for (const text of [
      'Changed 1',
      'Previous requirement',
      'Revised requirement',
      'New requirement'
    ])
      await expect(page.getByText(text, { exact: true })).toBeVisible()
    expect(inputs).toEqual({
      list: { module_path },
      compare: {
        module_path,
        from_baseline: '1.0',
        to_baseline: '2.0(A)',
        attributes: ['Object Heading', 'Object Text']
      }
    })
    expect(keys.size).toBe(2)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width + 1
    )
    await page.getByPlaceholder('/Project/Folder/Module').fill('/Another/Module')
    await expect(button('Compare baselines')).toHaveCount(0)
    expect(errors).toEqual([])
  })
}

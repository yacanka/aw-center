import { expect, test } from '@playwright/test'

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`project access is visible in ${theme} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      let assignedRoles: number[] | undefined
      let granted: number[] | undefined
      await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        if (!path.startsWith('/api/')) return route.fallback()
        let body: unknown = { count: 0, results: [], next: null, previous: null }
        if (path === '/api/session/') {
          body = {
            state: 'authenticated',
            user: { id: 1, username: '123456', is_staff: true, is_superuser: true, is_active: true }
          }
        } else if (path === '/api/users/preferences/') {
          body = { theme, has_particles: false }
        } else if (path === '/api/projects/') {
          body = []
        } else if (path === '/api/users/permissions/') {
          body = {
            count: 2,
            next: null,
            previous: null,
            results: [
              {
                id: 31,
                name: 'Use JIRA Watcher',
                codename: 'use_jira_watcher',
                content_type: { app_label: 'integrations' }
              },
              {
                id: 32,
                name: 'Use JIRA Documents',
                codename: 'use_jira_documents',
                content_type: { app_label: 'integrations' }
              }
            ]
          }
        } else if (path === '/api/users/groups/') {
          body = {
            count: 1,
            next: null,
            previous: null,
            results: [{ id: 10, name: 'Dashboard User', is_builtin: true, permissions: [] }]
          }
        } else if (path === '/api/users/2/' && route.request().method() === 'PATCH') {
          const update = route.request().postDataJSON()
          assignedRoles = update.groups
          granted = update.user_permissions
          body = { id: 2, ...update }
        } else if (path === '/api/users/') {
          body = {
            count: 1,
            next: null,
            previous: null,
            results: [
              {
                id: 2,
                username: '654321',
                is_active: false,
                project_access: [
                  {
                    project_id: 1,
                    project_name: 'Test project',
                    project_slug: 'test-project',
                    project_enabled: false,
                    domain: 'compliance',
                    application: 'Compliance documents',
                    role: 'manager',
                    sources: [
                      { kind: 'direct', group_id: null, group_name: null, role: 'viewer' },
                      { kind: 'group', group_id: 1, group_name: 'Reviewers', role: 'manager' }
                    ]
                  }
                ]
              }
            ]
          }
        } else if (path.startsWith('/api/releases/')) {
          return route.fulfill({ status: 204 })
        }
        return route.fulfill({ json: body })
      })
      await page.goto('/app/users')
      await page.locator('label').getByText('Shared roles', { exact: true }).click()
      const roleSearch = page.getByRole('textbox', { name: 'Find a role' })
      await roleSearch.fill('nonexistent role')
      await expect(page.getByText('No matching roles', { exact: true })).toBeVisible()
      await roleSearch.fill('dashboard')
      const systemRole = page.locator('article').filter({ hasText: 'Dashboard User' })
      await expect(
        systemRole.getByText('Project roles are assigned separately.', { exact: false })
      ).toBeVisible()
      await expect(systemRole.getByRole('button', { name: /Edit role|Delete/ })).toHaveCount(0)
      await page.getByRole('button', { name: 'Create role', exact: true }).click()
      const roleEditor = page.getByRole('dialog')
      await expect(roleEditor.getByText('Show selected only (0)')).toBeVisible()
      if (width === 1440) await expect(roleEditor).toHaveCSS('width', '960px')
      await roleEditor.getByRole('button', { name: 'Cancel', exact: true }).click()
      await page.locator('label').getByText('User directory', { exact: true }).click()
      const directory = page.locator(width === 390 ? '.mobile-directory' : '.desktop-directory')
      await expect(
        directory.getByText('Test project · Compliance documents · manager (project disabled)')
      ).toBeVisible()
      await directory.getByRole('button', { name: 'Manage', exact: true }).click()
      const modal = page.locator('.user-editor')
      if (width === 1440) {
        await expect(modal).toHaveCSS('width', '1120px')
        const table = directory.locator('table').first()
        expect((await table.boundingBox())!.width).toBeLessThanOrEqual(
          (await directory.boundingBox())!.width + 1
        )
      }
      await expect(modal.getByText('Direct assignment · viewer')).toBeVisible()
      await expect(modal.getByText('Via role: Reviewers · manager')).toBeVisible()
      await expect(modal.getByText('Project disabled', { exact: true })).toBeVisible()
      const jira = modal.getByRole('region', { name: 'JIRA applications' })
      await jira.getByRole('checkbox', { name: 'Watcher' }).click()
      await expect(jira.getByRole('checkbox', { name: 'Documents' })).not.toBeChecked()
      const direct = modal.getByRole('button', { name: 'Direct permissions (0)' })
      await direct.press('Enter')
      await expect(direct).toHaveAttribute('aria-expanded', 'true')
      await direct.press('Space')
      await expect(direct).toHaveAttribute('aria-expanded', 'false')
      await expect(modal).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(44, 44, 50)' : 'rgb(255, 255, 255)'
      )
      await page.screenshot({
        path: `test-results/project-access-${theme}-${width}.png`,
        fullPage: true,
        animations: 'disabled'
      })
      await modal.locator('.n-select').filter({ hasText: 'Find roles to assign' }).click()
      await page.getByText('Dashboard User', { exact: true }).last().click()
      const save = modal.getByRole('button', { name: 'Save changes', exact: true })
      await expect(save).toBeInViewport()
      await save.click()
      await expect(modal).not.toBeVisible()
      expect(assignedRoles).toEqual([10])
      expect(granted).toEqual([31])
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1
        )
      ).toBe(true)
    })
  }
}

test('a non-staff user with user permissions cannot navigate to the directory', async ({
  page
}) => {
  const administrativeRequests: string[] = []
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/session/')
      return route.fulfill({
        json: {
          state: 'authenticated',
          user: {
            id: 8,
            username: '654321',
            is_staff: false,
            is_active: true,
            permissions: ['view_user', 'add_user'].map((codename) => ({
              codename,
              content_type: { app_label: 'auth' }
            }))
          }
        }
      })
    if (path === '/api/users/preferences/') return route.fulfill({ json: { theme: 'light' } })
    if (path.startsWith('/api/users/')) administrativeRequests.push(path)
    return route.fulfill({ json: [] })
  })
  await page.goto('/app/users')
  await expect(page).toHaveURL(/\/app\/unauthorized/)
  await expect(page.getByRole('menuitem', { name: 'Users', exact: true })).toHaveCount(0)
  expect(administrativeRequests).toEqual([])
})

import { expect, test } from '@playwright/test'

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`compliance settings save and inherit ${theme} theme at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      let complianceRole = 'manager'
      let statuses = [
        {
          id: 'unknown',
          value: 'unknown',
          label: 'Unknown',
          usage_count: 0,
          can_delete: false,
          publication_stage: 'unknown',
          stage_locked: true
        },
        {
          id: 'used',
          value: 'in_review',
          label: 'In Review',
          usage_count: 2,
          can_delete: false,
          publication_stage: 'unknown',
          stage_locked: false
        }
      ]
      await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        if (!path.startsWith('/api/')) return route.fallback()
        let body: unknown = { count: 0, results: [], next: null, previous: null }
        if (path === '/api/session/')
          body = {
            state: 'authenticated',
            user: {
              id: 1,
              username: 'settings-test',
              is_active: true,
              is_staff: false,
              is_superuser: false
            }
          }
        else if (path === '/api/users/preferences/') body = { theme, has_particles: false }
        else if (path === '/api/projects/')
          body = [
            {
              slug: 'aesa',
              name: 'AESA',
              capabilities: ['compliance'],
              roles: { compliance: complianceRole, jira: null, organization: null }
            }
          ]
        else if (path.endsWith('/compliance-documents/statuses/')) {
          if (route.request().method() === 'POST') {
            const label = route.request().postDataJSON().label
            const item = {
              id: 'custom',
              value: 'custom_review',
              label,
              usage_count: 0,
              publication_stage: 'unknown',
              stage_locked: false,
              can_delete: true
            }
            statuses.push(item)
            return route.fulfill({ status: 201, json: item })
          }
          body = statuses
        } else if (path.endsWith('/compliance-documents/statuses/used/')) {
          expect(route.request().method()).toBe('PATCH')
          expect(route.request().postDataJSON()).toEqual({
            previous_stage: 'unknown',
            publication_stage: 'post'
          })
          statuses[1].publication_stage = 'post'
          body = statuses[1]
        } else if (path.endsWith('/compliance-documents/statuses/custom/')) {
          statuses = statuses.filter((item) => item.id !== 'custom')
          return route.fulfill({ status: 204 })
        } else if (path.endsWith('/compliance-documents/fields/'))
          body = {
            schema_version: 5,
            project: 'aesa',
            fields: [
              {
                key: 'document_name',
                label: 'Document Name',
                required: true,
                read_only: false,
                sortable: true,
                filter_kind: 'text'
              },
              {
                key: 'status',
                label: 'Status',
                required: false,
                read_only: false,
                sortable: false,
                filter_kind: 'none'
              },
              {
                key: 'document_no',
                label: 'Document No',
                required: false,
                read_only: false,
                sortable: true,
                filter_kind: 'text'
              }
            ]
          }
        else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
        return route.fulfill({ json: body })
      })
      await page.goto('/app/compdocs/aesa')
      await page.getByRole('button', { name: 'Compliance document settings' }).click()
      await expect(page).toHaveURL(/compdocs\/settings\?project=aesa/)
      await expect(
        page.getByRole('heading', { name: 'Compliance document settings' })
      ).toBeVisible()
      const statusCard = page
        .locator('.n-card')
        .filter({ has: page.getByText('Statuses', { exact: true }) })
      await expect(statusCard.getByText('In Review', { exact: true })).toBeVisible()
      await expect(statusCard.getByLabel('Publication stage · Unknown')).toHaveCount(0)
      const stage = statusCard.getByLabel('Publication stage · In Review')
      await stage.click()
      await page.locator('.n-base-select-menu').getByText('Published', { exact: true }).click()
      await expect(stage).toContainText('Published')
      await expect(
        statusCard.getByRole('button', { name: 'Delete', exact: true }).first()
      ).toBeDisabled()
      await statusCard.getByRole('textbox', { name: 'New status name' }).fill('Custom Review')
      await statusCard.getByRole('button', { name: 'Add status', exact: true }).click()
      await expect(statusCard.getByText('Custom Review', { exact: true })).toBeVisible()
      await expect(statusCard.getByRole('textbox', { name: 'New status name' })).toBeEnabled()
      await expect(statusCard.locator('.n-spin-body')).toHaveCount(0)
      await statusCard.getByRole('button', { name: 'Delete', exact: true }).last().click()
      await expect(
        page.getByText('Delete Custom Review? Existing history will be preserved.')
      ).toBeVisible()
      await page.screenshot({
        path: `test-results/compdoc-status-dialog-${theme}-${width}.png`,
        animations: 'disabled',
        fullPage: true
      })
      await page.getByRole('button', { name: 'Confirm', exact: true }).click()
      await expect(statusCard.getByText('Custom Review', { exact: true })).toHaveCount(0)
      const editor = page.locator('.column-editor')
      await expect(editor).toBeVisible()
      await expect(editor.locator('.column-row').first()).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(24, 24, 28)' : 'rgb(255, 255, 255)'
      )
      await page.locator('[aria-label="Rows per page"] input').fill('25')
      await page.locator('[aria-label="Rows per page"] input').blur()
      await page.getByRole('button', { name: 'Remove Status', exact: true }).click()
      await page.getByRole('button', { name: 'Move Document No up', exact: true }).click()
      page.once('dialog', (dialog) => dialog.dismiss())
      await page.getByRole('button', { name: 'Back to compliance documents' }).click()
      await expect(page).toHaveURL(/compdocs\/settings/)
      await page.getByRole('button', { name: 'Save settings', exact: true }).click()
      await expect(page.getByRole('button', { name: 'Save settings', exact: true })).toBeDisabled()
      await page.reload()
      await expect(page.locator('[aria-label="Rows per page"] input')).toHaveValue('25')
      await expect(editor.locator('.column-row')).toHaveCount(2)
      await expect(editor.locator('.column-row').first()).toHaveAttribute(
        'aria-label',
        'Document No'
      )
      await page.getByRole('button', { name: 'Recommended columns' }).click()
      await expect(editor.locator('.column-row')).toHaveCount(3)
      await page.getByRole('button', { name: 'Discard changes', exact: true }).click()
      await expect(editor.locator('.column-row')).toHaveCount(2)
      const dimensions = await page.evaluate(() => ({
        width: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth
      }))
      expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
      await expect(statusCard.locator('.n-spin-body')).toHaveCount(0)
      await page.screenshot({
        path: `test-results/compdoc-settings-${theme}-${width}.png`,
        animations: 'disabled',
        fullPage: true
      })
      await page.goto('/app/compdocs/settings?project=forbidden')
      await expect(
        page.getByText("You do not have permission to view this project's compliance documents.")
      ).toBeVisible()
      await expect(editor).toHaveCount(0)
      await page.route(
        '**/api/projects/aesa/compliance-documents/fields/',
        (route) =>
          route.fulfill({
            status: 503,
            json: { detail: 'Schema temporarily unavailable.', code: 'unavailable' }
          }),
        { times: 1 }
      )
      await page.goto('/app/compdocs/settings?project=aesa')
      await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible()
      await expect(statusCard.getByText('In Review', { exact: true })).toBeVisible()
      await expect(editor).toHaveCount(0)
      await page.getByRole('button', { name: 'Retry', exact: true }).click()
      await expect(editor.locator('.column-row')).toHaveCount(2)
      complianceRole = 'viewer'
      await page.reload()
      await expect(statusCard.getByText('In Review', { exact: true })).toBeVisible()
      await expect(stage).toHaveCount(0)
      await expect(statusCard.getByText('Published', { exact: true })).toBeVisible()
      await expect(statusCard.getByRole('button', { name: 'Add status', exact: true })).toHaveCount(
        0
      )
      await expect(statusCard.getByRole('button', { name: 'Delete', exact: true })).toHaveCount(0)
    })
  }
}

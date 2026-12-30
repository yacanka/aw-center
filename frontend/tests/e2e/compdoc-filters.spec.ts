import { expect, test } from '@playwright/test'

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`panel and ATA filters stay independent and visible in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      const browserErrors: string[] = []
      page.on('pageerror', (error) => browserErrors.push(error.message))
      const queries: URLSearchParams[] = []
      const writes: Record<string, unknown>[] = []
      const panels = [
        {
          id: 1,
          name: 'Systems',
          label: 'Systems',
          ata_chapters: [
            { id: 11, ata: '27-00', discipline: '' },
            { id: 12, ata: '28-00', discipline: '' }
          ]
        },
        {
          id: 3,
          name: 'Structures',
          label: 'Structures',
          ata_chapters: [{ id: 31, ata: '53-00', discipline: '' }]
        }
      ]
      await page.route('**/api/**', async (route) => {
        const url = new URL(route.request().url())
        const path = url.pathname
        if (!path.startsWith('/api/')) return route.fallback()
        let body: unknown = { count: 0, results: [], next: null, previous: null }
        if (path === '/api/session/')
          body = {
            state: 'authenticated',
            user: {
              id: 1,
              username: 'filter-test',
              is_active: true,
              is_staff: false,
              is_superuser: false
            }
          }
        else if (path === '/api/users/preferences/') body = { theme, has_particles: false }
        else if (path === '/api/projects/')
          body = [
            {
              slug: 'ozgur',
              name: 'OZGUR',
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'manager', jira: null, organization: null }
            }
          ]
        else if (path.endsWith('/compliance-documents/fields/'))
          body = {
            schema_version: 5,
            project: 'ozgur',
            fields: ['document_name', 'panel', 'ata', 'company'].map((key) => ({
              key,
              label: key,
              required: false,
              read_only: false,
              width: 160,
              default_visible: true,
              sortable: true,
              ellipsis: false,
              filter_kind: ['document_name', 'company'].includes(key) ? 'text' : 'select',
              choices: [],
              option_source: key === 'panel' ? 'panels' : key === 'ata' ? 'atas' : null
            }))
          }
        else if (path.endsWith('/compliance-documents/options/'))
          body =
            url.searchParams.get('kind') === 'ata'
              ? {
                  count: 4,
                  results: ['27-00', '28-00', '53-00', '99-00'].map((value) => ({
                    label: value,
                    value
                  })),
                  next: null,
                  previous: null
                }
              : { count: panels.length, results: panels, next: null, previous: null }
        else if (path.endsWith('/compliance-documents/statuses/')) body = []
        else if (path.endsWith('/compliance-documents/numbering-options/'))
          body = {
            provider: 'numarator',
            configured: false,
            available: false,
            supports: [],
            formats: []
          }
        else if (path.endsWith('/compliance-documents/')) {
          if (route.request().method() === 'POST') {
            const payload = route.request().postDataJSON() as Record<string, unknown>
            writes.push(payload)
            return route.fulfill({
              status: 201,
              json: { ...payload, id: 'document-created', version: 1, panel_name: 'Systems' }
            })
          }
          queries.push(url.searchParams)
        } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
        return route.fulfill({ json: body })
      })
      await page.goto('/app/compdocs/ozgur')
      await expect(page.locator('.protected-shell')).toBeVisible()
      expect(browserErrors).toEqual([])
      const panelIcon = page.getByLabel('Filter panel', { exact: true })
      const ataIcon = page.getByLabel('Filter ata', { exact: true })
      await expect(panelIcon).toBeVisible()
      const inactiveColor = await panelIcon.evaluate((node) => getComputedStyle(node).color)
      await panelIcon.click()
      await page.getByText('Systems', { exact: true }).click()
      await page
        .getByRole('button', { name: 'Confirm', exact: true })
        .filter({ visible: true })
        .click()
      await expect(page.getByText('Systems', { exact: true })).not.toBeVisible()
      await expect(panelIcon).toHaveClass(/compdoc-filter-icon--active/)
      await expect(panelIcon).toHaveCSS(
        'color',
        theme === 'dark' ? 'rgb(99, 226, 183)' : 'rgb(24, 160, 88)'
      )
      expect(await panelIcon.evaluate((node) => getComputedStyle(node).color)).not.toBe(
        inactiveColor
      )
      await expect(ataIcon).not.toHaveClass(/compdoc-filter-icon--active/)
      await expect.poll(() => queries.at(-1)?.getAll('panel_name')).toEqual(['Systems'])
      await ataIcon.click()
      await page.getByText('27-00', { exact: true }).click()
      await page
        .getByRole('button', { name: 'Confirm', exact: true })
        .filter({ visible: true })
        .click()
      await expect(page.getByText('27-00', { exact: true })).not.toBeVisible()
      await expect(ataIcon).toHaveClass(/compdoc-filter-icon--active/)
      await expect.poll(() => queries.at(-1)?.getAll('ata')).toEqual(['27-00'])
      expect(queries.at(-1)?.getAll('panel_name')).toEqual(['Systems'])
      await panelIcon.click()
      await page
        .getByRole('button', { name: 'Clear', exact: true })
        .filter({ visible: true })
        .click()
      await expect(panelIcon).not.toHaveClass(/compdoc-filter-icon--active/)
      await expect(ataIcon).toHaveClass(/compdoc-filter-icon--active/)
      await expect.poll(() => queries.at(-1)?.getAll('panel_name')).toEqual([])
      expect(queries.at(-1)?.getAll('ata')).toEqual(['27-00'])
      await page.reload()
      await expect(ataIcon).toHaveClass(/compdoc-filter-icon--active/)
      await expect(panelIcon).not.toHaveClass(/compdoc-filter-icon--active/)
      await expect(page.getByRole('button', { name: 'Clear filters and sort' })).toBeVisible()
      expect(queries.at(-1)?.getAll('ata')).toEqual(['27-00'])
      const dimensions = await page.evaluate(() => ({
        width: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth
      }))
      expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
      expect(browserErrors).toEqual([])
      await page.screenshot({
        path: `test-results/compdoc-filters-${theme}-${width}.png`,
        animations: 'disabled'
      })
      const companyIcon = page.getByLabel('Filter company', { exact: true })
      await companyIcon.click()
      await page.getByPlaceholder('Filter Company', { exact: true }).fill('Acme')
      await expect.poll(() => queries.at(-1)?.get('company')).toBe('Acme')
      await expect(companyIcon).toHaveClass(/compdoc-filter-icon--active/)
      const search = page.getByRole('textbox', { name: 'Search documents' })
      await search.fill('Acme')
      await expect.poll(() => queries.at(-1)?.get('search')).toBe('Acme')
      expect(queries.at(-1)?.get('company')).toBe('Acme')
      await page.getByRole('button', { name: 'Clear filters and sort' }).click()
      await expect.poll(() => queries.at(-1)?.has('company')).toBe(false)
      await page.getByRole('button', { name: 'New document', exact: true }).click()
      const dialog = page.getByRole('dialog')
      await expect(dialog).toBeVisible()
      const references = dialog.locator('.n-card').filter({
        has: page.getByText('References', { exact: true })
      })
      await expect(references.locator('.n-form-item-label')).toHaveText([
        'Document No',
        'Document Issue',
        'Cat',
        'MoC',
        'MoM No',
        'External responsible',
        'Requirements'
      ])
      const number = references.locator('input').nth(0)
      const issue = references.locator('input').nth(1)
      await expect(number).toBeEditable()
      await number.fill('TD-123')
      await issue.fill('B')
      const responsible = references
        .locator('.n-form-item')
        .filter({ has: page.getByText('External responsible', { exact: true }) })
        .locator('textarea')
      await expect(responsible).toHaveAttribute('maxlength', '1024')
      await responsible.fill('External contact')
      await responsible.press('Enter')
      await responsible.pressSequentially('Second contact')
      await expect(responsible).toHaveValue('External contact\nSecond contact')
      for (const label of ['Target Date', 'Revised Target Date', 'Release Date']) {
        await dialog.getByText(label, { exact: true }).scrollIntoViewIfNeeded()
        await expect(dialog.getByText(label, { exact: true })).toBeVisible()
      }
      await expect(dialog.getByText('Delivered', { exact: true })).toHaveCount(0)
      const dialogDimensions = await dialog.evaluate((node) => ({
        width: node.clientWidth,
        scroll: node.scrollWidth
      }))
      expect(dialogDimensions.scroll).toBeLessThanOrEqual(dialogDimensions.width + 1)
      expect(browserErrors).toEqual([])
      await page.screenshot({
        path: `test-results/compdoc-fields-${theme}-${width}.png`,
        animations: 'disabled',
        fullPage: true
      })
      const identity = dialog.locator('.n-card').filter({
        has: page.getByText('Identity', { exact: true })
      })
      const field = (label: string) =>
        identity.locator('.n-form-item').filter({
          has: page.getByText(label, { exact: true })
        })
      await field('Document Name').locator('input').fill('Document with two panels')
      await field('Company').locator('input').fill('Acme')
      await field('Panels').locator('.n-base-selection').click()
      await page
        .locator('.n-base-select-menu:visible')
        .getByText('Systems', { exact: true })
        .click()
      await page
        .locator('.n-base-select-menu:visible')
        .getByText('Structures', { exact: true })
        .click()
      await page.keyboard.press('Tab')
      const ata = field('ATA chapters · Systems').locator('.n-base-selection')
      await ata.click()
      await page.locator('.n-base-select-menu:visible').getByText('27-00', { exact: true }).click()
      await page.keyboard.press('Tab')
      await ata.hover()
      await ata.locator('.n-base-clear').click()
      await expect(field('Panels')).toContainText('Systems')
      await expect(field('ATA chapters · Systems')).toContainText('Select ATA chapters')
      // Structures has exactly one chapter. It must be selected without another user action.
      await expect(field('ATA chapters · Structures')).toContainText('53-00')
      await field('Panels').scrollIntoViewIfNeeded()
      await page.screenshot({
        path: `test-results/compdoc-ata-empty-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await dialog.getByRole('button', { name: 'Create', exact: true }).click()
      await expect(dialog).not.toBeVisible()
      expect(writes).toHaveLength(1)
      expect(writes[0]).toMatchObject({
        panel_assignments: [
          { panel: 1, name: 'Systems', ata_chapters: [] },
          { panel: 3, name: 'Structures', ata_chapters: ['53-00'] }
        ],
        unassigned_ata_chapters: [],
        document_name: 'Document with two panels',
        company: 'Acme',
        document_no: 'TD-123',
        document_issue: 'B',
        responsible: 'External contact\nSecond contact',
        cover_page: { number: '' }
      })
      for (const key of ['path', 'owner', 'owner_group', 'next_action_due_date']) {
        expect(writes[0]).not.toHaveProperty(key)
      }
      expect(browserErrors).toEqual([])
    })
  }
}

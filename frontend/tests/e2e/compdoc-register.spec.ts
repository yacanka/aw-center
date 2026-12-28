import { expect, test } from '@playwright/test'

const documents = [
  [
    'Flight Control System Analysis',
    'Flight Controls',
    '27',
    '03',
    'airworthiness_review',
    'Aw Review'
  ],
  ['Wing Static Strength Report', 'Structures', '57', '02', 'to_be_issued', 'In Design'],
  ['Fuel System Safety Assessment', 'Systems', '28', '01', 'delayed', 'Delayed'],
  [
    'Landing Gear Test Plan',
    'Landing Gear',
    '32',
    '04',
    'authority_approved',
    'Authority Approved'
  ],
  ['Electrical Load Analysis', 'Electrical', '24', '02', 'airworthiness_review', 'Aw Review'],
  ['Cabin Safety Assessment', 'Interiors', '25', '01', 'to_be_issued', 'In Design'],
  [
    'Engine Installation Report',
    'Powerplant',
    '71',
    '03',
    'authority_approved',
    'Authority Approved'
  ],
  ['Ice Protection Test Plan', 'Systems', '30', '02', 'to_be_issued', 'In Design']
].map(([document_name, panel_name, ata, document_issue, status, status_label], i) => ({
  id: 'doc-' + i,
  document_name,
  panel_name,
  ata,
  document_issue,
  status,
  status_label,
  document_no: 'ATL-0' + ata + '-00' + (i + 1),
  cover_page: { number: 'CP-' + i, issue: '01', version: 1 },
  version: 1,
  target_date: '2030-01-' + (14 + i)
}))
const fields = [
  'panel',
  'ata',
  'company',
  'document_name',
  'cover_page',
  'document_no',
  'document_issue',
  'status',
  'target_date',
  'release_date'
].map((key) => ({
  key,
  label: key === 'ata' ? 'ATA' : key.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
  filter_kind: key.endsWith('date')
    ? 'date'
    : ['panel', 'ata', 'status'].includes(key)
      ? 'select'
      : 'text',
  option_source: key === 'panel' ? 'panels' : key === 'ata' ? 'atas' : null,
  choices: key === 'status' ? [{ label: 'Aw Review', value: 'airworthiness_review' }] : [],
  sortable: true,
  required: false,
  read_only: false
}))
for (const theme of ['light', 'dark']) {
  for (const width of [1440, 390]) {
    test(
      'document register layout, filters and custom number placement ' + theme + ' ' + width,
      async ({ page }) => {
        await page.setViewportSize({ width, height: 900 })
        const errors: string[] = []
        page.on('pageerror', (e) => errors.push(e.message))
        const queries: URLSearchParams[] = []
        await page.route('**/api/**', async (route) => {
          const { pathname: path, searchParams } = new URL(route.request().url())
          let json: unknown = { count: 0, next: null, previous: null, results: [] }
          if (path === '/api/session/')
            json = { state: 'authenticated', user: { id: 1, username: 'Alex', is_active: true } }
          else if (path === '/api/users/preferences/') json = { theme, has_particles: false }
          else if (path === '/api/projects/')
            json = [
              {
                slug: 'atlas',
                name: 'Atlas X1',
                capabilities: ['compliance'],
                roles: { compliance: 'manager', jira: null, organization: null }
              }
            ]
          else if (path.endsWith('/fields/')) json = { schema_version: 5, project: 'atlas', fields }
          else if (path.endsWith('/statuses/')) json = []
          else if (path === '/api/projects/atlas/compliance-documents/doc-0/cover-page/')
            return route.fulfill({
              contentType:
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
              body: 'Synthetic cover'
            })
          else if (path.endsWith('/compliance-documents/')) {
            queries.push(searchParams)
            json = { count: 128, results: documents, next: null, previous: null }
          } else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
          await route.fulfill({ json })
        })
        await page.goto('/app/compdocs/atlas')
        const number = page.locator('.compdoc-number').first()
        await expect(number).toHaveText('ATL-027-001')
        await expect(page.getByRole('heading', { name: 'Compliance Docs 128' })).toBeVisible()
        await expect(page.locator('.page-range')).toContainText('1–8 of 128')
        const holders = page.locator('.status-with-holder small')
        await expect(holders.first()).toHaveText('Airworthiness')
        await expect(holders.nth(1)).toHaveText('Design')
        await expect(holders.nth(3)).toHaveText('None')
        if (width === 1440) {
          await page.setViewportSize({ width: 2200, height: 900 })
          await expect
            .poll(() => page.locator('.compdoc-grid').evaluate((el) => el.clientWidth))
            .toBeGreaterThan(1800)
          await page.setViewportSize({ width, height: 900 })
        }
        await expect(page.locator('th')).toHaveText([
          'Document',
          'Panel',
          'ATA',
          'Issue',
          'Status',
          'Target date',
          ''
        ])
        await expect(page.getByRole('link', { name: 'Select project · Atlas X1' })).toBeVisible()
        expect(
          await page.locator('.protected-scroll').evaluate((el) => el.scrollWidth - el.clientWidth)
        ).toBeLessThanOrEqual(1)
        if (width > 900) {
          const clipped = await page
            .locator('th .n-ellipsis')
            .evaluateAll((labels) =>
              labels
                .filter((label) => label.scrollWidth > label.clientWidth)
                .map((label) => label.textContent)
            )
          expect(clipped).toEqual([])
          await page.locator('.compdoc-document').nth(1).hover()
        }
        await page.screenshot({
          path: 'test-results/register-' + theme + '-' + width + '.png',
          animations: 'disabled'
        })
        const size = page.getByLabel('Page Size', { exact: true })
        await size.fill('17')
        await size.press('Enter')
        await expect.poll(() => queries.at(-1)?.get('page_size')).toBe('17')
        await page.getByRole('button', { name: 'per page' }).click()
        await page.locator('.n-dropdown-menu').getByText('8', { exact: true }).click()
        await expect.poll(() => queries.at(-1)?.get('page_size')).toBe('8')
        await page.getByRole('button', { name: 'Filters', exact: true }).click()
        const drawer = page.locator('.n-drawer-content')
        await drawer.getByRole('textbox', { name: 'Document No', exact: true }).fill('ATL-027')
        await drawer.getByRole('button', { name: 'Apply' }).click()
        await expect.poll(() => queries.at(-1)?.get('document_no')).toBe('ATL-027')
        await page.getByRole('button', { name: 'Clear filters and sort' }).click()
        await expect.poll(() => queries.at(-1)?.has('document_no')).toBe(false)
        await page.getByRole('button', { name: 'Columns', exact: true }).click()
        await drawer.getByText('Show number under document name').click()
        await drawer.getByRole('button', { name: 'Apply' }).click()
        await expect(page.getByRole('columnheader', { name: 'Document No' })).toBeVisible()
        await expect(number).toHaveCount(0)
        await page.reload()
        await expect(page.getByRole('columnheader', { name: 'Document No' })).toBeVisible()
        await expect(page.getByText('ATL-027-001', { exact: true })).toBeVisible()
        await page.getByRole('button', { name: 'Columns', exact: true }).click()
        await drawer.getByRole('button', { name: 'Recommended columns' }).click()
        await drawer.getByRole('button', { name: 'Apply' }).click()
        await expect(number).toHaveText('ATL-027-001')
        const row = page.getByRole('row', { name: /Flight Control System Analysis/ })
        await row.click({ button: 'right' })
        const download = page.waitForEvent('download')
        await page.getByText('Create cover page', { exact: true }).click()
        expect((await download).suggestedFilename()).toBe('cover-doc-0.docx')
        await row.press('Shift+F10')
        await page.getByText('Edit', { exact: true }).click()
        const editor = page.getByRole('dialog')
        await expect(editor.getByRole('textbox', { name: 'Document Name' })).toHaveValue(
          documents[0].document_name
        )
        await expect(editor.getByRole('button', { name: 'Update', exact: true })).toBeVisible()
        await page.keyboard.press('Escape')
        await expect(editor).toHaveCount(0)
        await page.getByRole('button', { name: 'Actions · Flight Control System Analysis' }).click()
        await page.getByText('Open workspace', { exact: true }).click()
        await expect(page.getByText('Overview', { exact: true }).first()).toBeVisible()
        await expect(drawer.getByText('Export all active documents to Excel')).toHaveCount(0)
        await drawer.getByRole('button', { name: 'Full details' }).click()
        await expect(page.getByText('Document Information', { exact: true })).toBeVisible()
        await expect(page.getByText('Legacy field history')).toHaveCount(0)
        expect(errors).toEqual([])
      }
    )
  }
}

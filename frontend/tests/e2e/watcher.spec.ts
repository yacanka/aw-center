import { expect, test, type Page } from '@playwright/test'

async function shell(page: Page, theme: string) {
  const record = {
    id: 'record-1',
    issue: 'CHN-42',
    title: 'Change document',
    active: true,
    version: 1,
    project_slugs: ['hys'],
    jira_issue_url: 'https://jira.example.test/browse/CHN-42'
  }
  const state = {
    records: [] as (typeof record)[],
    failStatus: false,
    failList: false,
    reminders: 0,
    checks: 0,
    statusRequests: 0,
    importGate: null as Promise<void> | null,
    importStarted: false,
    subtasks: [
      {
        issue: 'CHN-43',
        title: 'Safety review',
        status: 'In Review',
        completed: false,
        jira_issue_url: 'https://jira.example.test/browse/CHN-43'
      },
      {
        issue: 'CHN-44',
        title: 'Software review',
        status: 'Done',
        completed: true,
        jira_issue_url: 'https://jira.example.test/browse/CHN-44'
      }
    ],
    role: 'operator',
    jiraTitle: 'Change document',
    issueStatus: 'In Progress',
    issueCompleted: false,
    hasSubtasks: true,
    preferences: { outstanding_only: false, detail_fields: {} as Record<string, string[]> },
    queries: [] as URLSearchParams[],
    listGate: null as Promise<void> | null,
    seed: record
  }
  await page.route('**/api/**', async (route) => {
    if (route.request().url().endsWith('/jira/projects/?availability=1'))
      return route.fulfill({ json: { jira: true, office: true } })
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.fallback()
    let body: unknown = { count: 0, next: null, previous: null, results: [] }
    if (path === '/api/session/')
      body = {
        state: 'authenticated',
        user: {
          id: 7,
          username: 'operator',
          permissions: [
            { codename: 'use_jira_watcher', content_type: { app_label: 'integrations' } }
          ],
          is_superuser: false
        }
      }
    else if (path === '/api/users/preferences/') body = { theme, has_particles: false }
    else if (path === '/api/integrations/jira/watcher/preferences/') {
      if (route.request().method() === 'PATCH') {
        const patch = route.request().postDataJSON()
        if ('outstanding_only' in patch) state.preferences.outstanding_only = patch.outstanding_only
        if (patch.project_slug)
          state.preferences.detail_fields[patch.project_slug] = patch.detail_field_ids
      }
      body = state.preferences
    } else if (path === '/api/integrations/jira/projects/')
      body = [
        {
          slug: 'hys',
          name: 'HYS',
          capabilities: ['jira'],
          roles: { jira: state.role, compliance: null, organization: null }
        }
      ]
    else if (path === '/api/integrations/jira/session/')
      body = { state: 'connected', expires_at: '2027-01-01T00:00:00Z' }
    else if (path === '/api/integrations/jira/records/import/') {
      state.importStarted = true
      if (state.importGate) await state.importGate
      expect(route.request().postDataJSON()).toEqual({
        issue: 'https://jira.example.test/browse/CHN-42'
      })
      state.records = [{ ...record }]
      body = record
    } else if (path.endsWith('/status/')) {
      const batch = path === '/api/integrations/jira/records/status/'
      const ids: string[] = batch ? route.request().postDataJSON().record_ids : []
      state.statusRequests++
      state.checks += batch ? ids.length : 1
      if (state.failStatus)
        return route.fulfill({
          status: 502,
          json: { detail: 'JIRA unavailable. Retry.', code: 'DCC_WATCHER_JIRA_UNAVAILABLE' }
        })
      const status = {
        ...record,
        title: state.jiraTitle,
        status: state.issueStatus,
        completed: false,
        issue_completed: state.issueCompleted,
        record_version: 2,
        detail_fields: [
          { id: 'customfield_45000', label: 'ECD number', value: 'ECD-1' },
          { id: 'customfield_45001', label: 'Revision', value: 'A' },
          { id: 'customfield_45002', label: 'DCC number', value: 'DCC-1' },
          { id: 'customfield_12345', label: 'Review discipline', value: 'Safety' }
        ],
        checked_at: '2026-10-05T10:00:00Z',
        ecd_number: 'ECD-1',
        ecd_revision: 'A',
        dcc_number: 'DCC-1',
        subtasks: state.hasSubtasks ? state.subtasks : []
      }
      body = batch
        ? {
            results: ids.map((id) => ({
              id,
              status: { ...status, issue: state.records.find((row) => row.id === id)?.issue }
            }))
          }
        : status
    } else if (path === '/api/integrations/jira/records/record-1/') {
      const values = route.request().postDataJSON()
      if (route.request().method() === 'DELETE') {
        expect(values).toEqual({ version: 2 })
        state.records = []
        return route.fulfill({ status: 204 })
      }
      expect(values.version).toBe(1)
      state.records[0] = { ...record, ...values, version: 2 }
      body = state.records[0]
    } else if (path === '/api/integrations/jira/records/') {
      if (state.failList)
        return route.fulfill({
          status: 503,
          json: { detail: 'Temporarily unavailable.', code: 'UNAVAILABLE' }
        })
      const query = new URL(route.request().url()).searchParams
      state.queries.push(query)
      const gate = state.listGate
      state.listGate = null
      const results = state.records.filter(
        (item) =>
          item.title.toLowerCase().includes((query.get('title') || '').toLowerCase()) &&
          item.issue.includes(query.get('issue') || '') &&
          (!query.has('active') || String(item.active) === query.get('active'))
      )
      const size = Number(query.get('page_size') || 12)
      const start = (Number(query.get('page') || 1) - 1) * size
      body = {
        count: results.length,
        next: null,
        previous: null,
        results: results.slice(start, start + size)
      }
      if (gate) await gate
    } else if (path.endsWith('/reminder-draft/')) {
      expect(route.request().postDataJSON()).toEqual({
        version: 2,
        ccb_no: 12,
        due_date: '2026-10-20'
      })
      expect(route.request().headers()['idempotency-key']).toBeUndefined()
      state.reminders++
      body = {
        to: ['one@example.invalid', 'two@example.invalid'],
        subject: '[TEST] CCB 12 · Açık Görev Hatırlatması',
        issue: record.issue,
        title: record.title,
        jira_url: record.jira_issue_url,
        ccb_no: 12,
        due_date: '2026-10-20'
      }
    } else if (path === '/api/integrations/jira/assessments/')
      body = {
        document: { title: 'Change' },
        assessment: '1: Safety Panel Assessment: Major - Specialist review needed.'
      }
    else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    return route.fulfill({ json: body })
  })
  return state
}
test('operator can open the ECR link in another tab', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await shell(page, 'light')
  await page.goto('/app/jira')
  const link = page.getByRole('link', { name: 'Create from ECR' })
  await expect(link).toHaveAttribute('href', '/app/task/ecr')
  const opened = page.context().waitForEvent('page')
  await link.click({ button: 'middle' })
  const tab = await opened
  await expect(tab).toHaveURL(/\/app\/task\/ecr$/)
  await expect(page).toHaveURL(/\/app\/jira$/)
})

test('recognizes a pasted tracked link without importing it twice', async ({ page }) => {
  const state = await shell(page, 'light')
  state.records = [{ ...state.seed }]
  await page.goto('/app/jira?jira_tab=watcher')
  await expect(page.getByRole('button', { name: 'More actions for CHN-42' })).toBeVisible()
  await page.getByRole('button', { name: 'Add JIRA issue', exact: true }).click()
  await page
    .getByRole('textbox', { name: 'JIRA issue URL or key' })
    .evaluate((field: HTMLInputElement) => {
      field.value = 'https://jira.example.test/browse/CHN-42?tab=notes'
      field.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertFromPaste' }))
    })
  await expect(page.getByText(/CHN-42 is already tracked/)).toBeVisible()
  await page.getByRole('button', { name: 'Open tracked issue' }).click()
  await expect(page.getByRole('button', { name: 'Close details' })).toBeVisible()
  expect(state.importStarted).toBe(false)
})

for (const theme of ['light', 'dark']) {
  for (const width of [375, 1440]) {
    test(`Watcher workflow ${theme} ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      const errors: string[] = []
      page.on('pageerror', (error) => errors.push(error.message))
      const state = await shell(page, theme)
      await page.goto('/app/jira')
      await expect(page.getByText('Your watchlist is empty')).toBeVisible()
      await expect(page.getByText(/^(Total: 0|0 issues|0 of 0)/)).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Clear filters' })).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Sync this page' })).toHaveCount(0)
      await page.getByRole('button', { name: 'Add JIRA issue', exact: true }).click()
      const modal = page.locator('.n-modal:visible')
      await modal.locator('input').fill('https://jira.example.test/browse/CHN-42')
      await modal.getByRole('button', { name: 'Add issue', exact: true }).click()
      await expect(page.locator('.n-modal-mask')).toHaveCount(0)
      await expect(page.getByText('Progressing', { exact: true })).toBeVisible()
      await expect(page.getByText('1 issue', { exact: true })).toBeVisible()
      await page.screenshot({
        path: test.info().outputPath('watchlist.png'),
        fullPage: true,
        animations: 'disabled'
      })
      await page.getByRole('button', { name: 'Details', exact: true }).click()
      await expect(page.getByText('Safety review', { exact: true })).toBeVisible()
      await expect(page.getByText('In Review', { exact: true })).toBeVisible()
      await expect
        .poll(() =>
          page.locator('.n-drawer').evaluate((element) => {
            const bounds = element.getBoundingClientRect()
            return Math.round(bounds.right - window.innerWidth)
          })
        )
        .toBe(0)
      await page.screenshot({
        path: test.info().outputPath('watcher.png'),
        fullPage: true,
        animations: 'disabled'
      })
      await page.locator('.n-drawer-header__close').click()
      state.failStatus = true
      await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
      await page.getByRole('menuitem', { name: 'Check status', exact: true }).click()
      await expect(page.getByText('JIRA unavailable. Retry.', { exact: true })).toBeVisible()
      await expect(page.getByText('Progressing', { exact: true })).toHaveCount(0)
      state.failStatus = false
      await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
      await page.getByRole('menuitem', { name: 'Check status', exact: true }).click()
      await expect(page.getByText('Progressing', { exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
      await expect(page.getByRole('menuitem', { name: 'Edit', exact: true })).toHaveCount(0)
      await page.keyboard.press('Escape')
      // Never touch the OS clipboard or launch a real mail client in automated runs.
      await page.evaluate(() => {
        const root = document.documentElement.dataset
        const click = HTMLAnchorElement.prototype.click
        HTMLAnchorElement.prototype.click = function () {
          if (this.protocol === 'mailto:') root.reminder = this.href
          else click.call(this)
        }
        let attempts = 0
        Object.defineProperty(navigator.clipboard, 'write', {
          value: async ([item]: ClipboardItem[]) => {
            if (++attempts === 1) throw new DOMException('Denied', 'NotAllowedError')
            root.html = await (await item.getType('text/html')).text()
            root.plain = await (await item.getType('text/plain')).text()
          }
        })
      })
      await page.getByRole('button', { name: 'Prepare reminder', exact: true }).click()
      await modal.getByPlaceholder('CCB numarası').fill('12')
      await modal.locator('.n-date-picker input').fill('20.10.2026')
      await modal.locator('.n-date-picker input').press('Tab')
      const prepare = modal.getByRole('button', { name: 'Kopyala ve Outlook’u aç', exact: true })
      await prepare.click()
      await expect(modal.getByText(/İleti panoya kopyalanamadı/)).toBeVisible()
      expect(await page.locator('html').getAttribute('data-reminder')).toBeNull()
      await prepare.click()
      await expect(modal.getByText(/İleti panoya kopyalandı/)).toBeVisible()
      expect(state.reminders).toBe(2)
      const output = await page.evaluate(() => ({ ...document.documentElement.dataset }))
      expect(decodeURIComponent(output.reminder!)).toBe(
        'mailto:one@example.invalid,two@example.invalid?subject=[TEST] CCB 12 · Açık Görev Hatırlatması'
      )
      expect(output.html).toContain('src="data:image/png;base64,')
      expect(output.html).toContain('href="https://jira.example.test/browse/CHN-42"')
      expect(output.plain).toContain('20.10.2026 tarihine kadar')
      expect(await modal.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
      await page.screenshot({
        path: test.info().outputPath('reminder.png'),
        animations: 'disabled'
      })
      await modal.getByRole('button', { name: 'Kapat', exact: true }).click()
      await expect(page.locator('.n-modal-mask')).toHaveCount(0)
      if (width < 900) {
        await page.getByRole('button', { name: 'More tools' }).click()
        await page.getByRole('menuitem', { name: 'Assessment', exact: true }).click()
      } else {
        await page.getByRole('button', { name: 'Assessment', exact: true }).click()
      }
      await expect(
        modal.getByText('including names and technical descriptions', { exact: false })
      ).toBeVisible()
      await expect(
        modal.getByText('The PDF file itself is not sent.', { exact: false })
      ).toBeVisible()
      expect(
        await modal.evaluate((element) => element.scrollWidth <= element.clientWidth + 1)
      ).toBe(true)
      await modal.locator('input[type=file]').setInputFiles({
        name: 'ecr.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('%PDF-1.4\n%%EOF')
      })
      await modal.getByRole('button', { name: 'Assess document', exact: true }).click()
      await expect(
        modal.getByText('1: Safety Panel Assessment: Major - Specialist review needed.', {
          exact: true
        })
      ).toBeVisible()
      await page.screenshot({
        path: test.info().outputPath('assessment.png'),
        fullPage: true,
        animations: 'disabled'
      })
      await modal.locator('.n-card-header__close').click()
      await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
      await page.getByRole('menuitem', { name: 'Remove', exact: true }).click()
      await page.locator('.n-dialog').getByRole('button', { name: 'Remove', exact: true }).click()
      await expect(page.getByText('Change document', { exact: true })).toHaveCount(0)
      const dimensions = await page.evaluate(() => ({
        width: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth
      }))
      expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
      expect(errors).toEqual([])
    })
  }
}

test('filters, retries and keyboard details work in landscape with reduced motion', async ({
  page
}) => {
  await page.setViewportSize({ width: 820, height: 390 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const state = await shell(page, 'dark')
  state.records = [
    {
      ...state.seed,
      title:
        'A long engineering change title with multiple affected aircraft configurations and review disciplines'
    }
  ]
  await page.goto('/app/jira')
  await expect(page.getByText('Not checked yet', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  await page.getByRole('textbox', { name: 'Filter by title' }).fill('unmatched')
  await expect(page.getByText('No issues match these filters')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters', exact: true }).click()
  await expect(page.getByText('Not checked yet', { exact: true })).toBeVisible()
  expect(state.checks).toBe(0)
  const details = page.getByRole('button', { name: 'Details', exact: true })
  await details.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Software review', { exact: true })).toBeVisible()
  expect(state.checks).toBe(1)
  await page.getByRole('checkbox', { name: 'Outstanding only' }).check()
  await expect(page.getByText('Software review', { exact: true })).toHaveCount(0)
  await expect(page.getByText('Safety review', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Close details' }).click()
  // Drawer teardown restores focus before the next keyboard interaction.
  await expect(page.getByRole('dialog')).toHaveCount(0)
  const moreActions = page.getByRole('button', { name: 'More actions for CHN-42' })
  await moreActions.focus()
  await expect(moreActions).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('menu', { name: 'Actions for CHN-42' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect.poll(() => state.checks).toBe(2)
  state.failList = true
  await page.getByRole('textbox', { name: 'Filter by issue key' }).fill('CHN')
  await expect(page.getByText('Could not load tracked issues')).toBeVisible()
  state.failList = false
  await page.getByRole('button', { name: 'Try again', exact: true }).click()
  await expect(page.getByText('1 issue', { exact: true })).toBeVisible()
  const dimensions = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth
  }))
  expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width + 1)
})

test('Watcher grant allows mutations regardless of a project viewer role', async ({ page }) => {
  const state = await shell(page, 'light')
  state.role = 'viewer'
  state.records = [state.seed]
  await page.goto('/app/jira')
  await expect(page.getByRole('button', { name: 'Add JIRA issue', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Prepare reminder', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'Details', exact: true }).click()
  await expect(page.getByText('Safety review', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Close details' }).click()
  await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
  await expect(page.getByRole('menuitem', { name: 'Edit', exact: true })).toHaveCount(0)
  await expect(page.getByRole('menuitem', { name: 'Remove', exact: true })).toHaveAttribute(
    'aria-disabled',
    'false'
  )
})

test('an issue with no subtasks has the same empty state with Outstanding only enabled', async ({
  page
}) => {
  await page.setViewportSize({ width: 375, height: 900 })
  const state = await shell(page, 'dark')
  state.records = [state.seed]
  state.hasSubtasks = false
  state.preferences.outstanding_only = true
  await page.goto('/app/jira')
  await page.getByRole('button', { name: 'Details', exact: true }).click()
  await expect(page.getByText('No subtasks on this issue', { exact: true })).toBeVisible()
  await expect(page.getByRole('checkbox', { name: 'Outstanding only' })).toHaveCount(0)
})

test('Escape cannot dismiss an import while it is being saved', async ({ page }) => {
  const state = await shell(page, 'light')
  let release = () => {}
  state.importGate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.goto('/app/jira')
  await page.getByRole('button', { name: 'Add JIRA issue', exact: true }).click()
  const modal = page.locator('.n-modal:visible')
  await modal
    .getByRole('textbox', { name: 'JIRA issue URL or key' })
    .fill('https://jira.example.test/browse/CHN-42')
  await modal.getByRole('button', { name: 'Add issue', exact: true }).click()
  await expect.poll(() => state.importStarted).toBe(true)
  await page.keyboard.press('Escape')
  await expect(modal).toBeVisible()
  await expect(modal.getByRole('button', { name: 'Cancel', exact: true })).toBeDisabled()
  release()
  await expect(modal).toHaveCount(0)
  await expect(page.getByText('Progressing', { exact: true })).toBeVisible()
})

test('desktop double-click opens details and remembers the user subtask preference', async ({
  page
}) => {
  await page.setViewportSize({ width: 1600, height: 900 })
  const state = await shell(page, 'light')
  state.records = [state.seed]
  state.preferences.detail_fields.hys = ['customfield_12345']
  await page.goto('/app/jira')
  await page.locator('.n-data-table-tr').filter({ hasText: 'Change document' }).dblclick()
  await expect(page.getByText('Review discipline', { exact: true })).toBeVisible()
  await expect(page.getByText('ECD number', { exact: true })).toHaveCount(0)
  await page.getByRole('checkbox', { name: 'Outstanding only' }).check()
  await expect.poll(() => state.preferences.outstanding_only).toBe(true)
  await page.getByRole('button', { name: 'Close details' }).click()
  await page.reload()
  await page.locator('.n-data-table-tr').filter({ hasText: 'Change document' }).dblclick()
  await expect(page.getByRole('checkbox', { name: 'Outstanding only' })).toBeChecked()
  await expect(page.getByText('Software review', { exact: true })).toHaveCount(0)
  await expect(page.getByText('Safety review', { exact: true })).toBeVisible()
})

test('Watcher only offers page sync for records in the same project', async ({ page }) => {
  const state = await shell(page, 'light')
  const second = { ...state.seed, id: 'record-2', issue: 'CHN-43', title: 'Another document' }
  state.records = [state.seed, { ...second, project_slugs: ['other'] }]
  await page.goto('/app/jira')
  await expect(page.getByText('Another document', { exact: true })).toBeVisible()
  const sync = page.getByRole('button', { name: 'Sync this page', exact: true })
  await expect(sync).toHaveCount(0)
  expect(state.checks).toBe(0)
  state.records = [state.seed, second]
  await page.reload()
  await sync.click()
  await expect.poll(() => state.checks).toBe(2)
  expect(state.statusRequests).toBe(1)
})

test('live desktop column filters reload and clear without active gating', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 })
  const state = await shell(page, 'dark')
  state.records = [{ ...state.seed, active: false }]
  await page.goto('/app/jira')
  await expect(page.getByText('Change document', { exact: true })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Subtasks status' })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Issue status' })).toBeVisible()
  await page.getByRole('button', { name: 'Sync this page', exact: true }).click()
  await expect.poll(() => state.checks).toBe(1)
  await expect(page.getByRole('button', { name: 'Prepare reminder', exact: true })).toBeEnabled()
  await page.getByRole('columnheader', { name: 'Title' }).locator('.n-data-table-filter').click()
  await page.getByPlaceholder('Filter Title', { exact: true }).fill('unmatched')
  await expect(page.getByText('No issues match these filters')).toBeVisible()
  await expect.poll(() => state.queries.at(-1)?.get('title')).toBe('unmatched')
  await page.getByRole('button', { name: 'Clear filters', exact: true }).first().click()
  await expect(page.getByText('Change document', { exact: true })).toBeVisible()
  expect(state.queries.at(-1)?.has('title')).toBe(false)
  expect(state.queries.every((query) => !query.has('active'))).toBe(true)
})

test('live filters reset pagination and ignore a response that arrives during debounce', async ({
  page
}) => {
  await page.setViewportSize({ width: 820, height: 700 })
  const state = await shell(page, 'dark')
  state.records = Array.from({ length: 25 }, (_, index) => ({
    ...state.seed,
    id: `record-${index}`,
    issue: `CHN-${100 + index}`,
    title: `Change document ${index}`
  }))
  await page.goto('/app/jira')
  await page.locator('.n-pagination-item').filter({ hasText: /^2$/ }).click()
  await expect(page.getByText('Change document 12', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  let release = () => {}
  state.listGate = new Promise((resolve) => {
    release = resolve
  })
  const title = page.getByRole('textbox', { name: 'Filter by title' })
  await title.fill('unmatched')
  await expect.poll(() => state.queries.at(-1)?.get('title')).toBe('unmatched')
  expect(state.queries.at(-1)?.get('page')).toBe('1')
  await title.fill('Change document')
  release()
  await expect(page.getByText('Change document 12', { exact: true })).toBeVisible()
  await expect(page.getByText('Change document 0', { exact: true })).toBeVisible()
  await expect(page.getByText('25 issues', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters', exact: true }).click()
  await expect.poll(() => state.queries.at(-1)?.has('title')).toBe(false)
  expect(state.queries.at(-1)?.get('page')).toBe('1')
})

test('Jira sync updates the title while parent and subtask status stay independent', async ({
  page
}) => {
  await page.setViewportSize({ width: 1600, height: 900 })
  const state = await shell(page, 'light')
  state.records = [{ ...state.seed, title: 'Old title' }]
  state.jiraTitle = 'Trusted Jira summary'
  state.issueStatus = 'Done'
  state.issueCompleted = true
  await page.goto('/app/jira')
  await page.getByRole('button', { name: 'Sync this page', exact: true }).click()
  const row = page.locator('.n-data-table-tr').filter({ hasText: 'Trusted Jira summary' })
  await expect(row).toBeVisible()
  await expect(page.getByText('Old title', { exact: true })).toHaveCount(0)
  await expect(row.getByText('Done', { exact: true })).toBeVisible()
  await expect(row.getByText('Progressing', { exact: true })).toBeVisible()
  await expect(row.getByText('1 of 2 subtasks complete', { exact: true })).toBeVisible()
})

test('a delayed list cannot undo metadata synchronized through settings', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 900 })
  const state = await shell(page, 'light')
  state.records = [{ ...state.seed }]
  await page.goto('/app/jira')
  await expect(page.getByRole('button', { name: 'More actions for CHN-42' })).toBeVisible()
  let releaseList!: () => void
  state.listGate = new Promise<void>((resolve) => {
    releaseList = resolve
  })
  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  await page.getByRole('textbox', { name: 'Filter by issue key' }).fill('CHN')
  await expect.poll(() => Boolean(state.listGate)).toBe(false)
  await page.getByRole('button', { name: 'Watcher settings', exact: true }).click()
  await expect(page.locator('.n-select[aria-label="Watcher detail fields"]')).toBeVisible()
  await page.keyboard.press('Escape')
  releaseList()
  await expect(page.getByText('1 issue', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'More actions for CHN-42' }).click()
  await page.getByRole('menuitem', { name: 'Remove', exact: true }).click()
  await page.getByRole('button', { name: 'Remove', exact: true }).click()
  await expect.poll(() => state.records).toEqual([])
})

for (const theme of ['light', 'dark']) {
  test(`laptop issue review with keyboard in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 })
    const state = await shell(page, theme)
    state.records = [state.seed]
    const example = state.subtasks[0]
    state.subtasks = Array.from({ length: 12 }, (_, i) => ({
      ...example,
      issue: 'CHN-' + (43 + i),
      title: 'Review aircraft configuration ' + (i + 1),
      jira_issue_url: 'https://jira.example.test/browse/CHN-' + (43 + i)
    }))
    await page.goto('/app/jira?jira_tab=watcher', { waitUntil: 'networkidle' })
    const toggle = page.getByRole('button', { name: 'Filters', exact: true })
    await toggle.press('Enter')
    const key = page.getByRole('textbox', { name: 'Filter by issue key' })
    await expect(key).toBeFocused()
    await key.fill('CHN-42')
    await expect.poll(() => state.queries.at(-1)?.get('issue')).toBe('CHN-42')
    await key.press('Tab')
    await page.keyboard.press('Escape')
    await expect(toggle).toBeFocused()
    await expect(page.getByText('Issue key: CHN-42', { exact: true })).toBeVisible()
    const details = page.getByRole('button', { name: 'Details', exact: true })
    await details.press('Enter')
    const drawer = page.getByRole('dialog')
    await expect(
      drawer.getByText('Review aircraft configuration 12', { exact: true })
    ).toBeAttached()
    const first = drawer.locator('.subtask-list li').first()
    expect((await first.boundingBox())!.height).toBeLessThan(56)
    const sixth = drawer.locator('.subtask-list li').nth(5)
    const footer = drawer.getByRole('button', { name: 'Close details' })
    const sixthBox = (await sixth.boundingBox())!
    expect(sixthBox.y + sixthBox.height).toBeLessThan((await footer.boundingBox())!.y)
    await page.screenshot({
      path: test.info().outputPath('laptop-review.png'),
      animations: 'disabled'
    })
    await page.keyboard.press('Escape')
    await expect(drawer).toHaveCount(0)
    await expect(details).toBeFocused()
  })
}

test('outstanding filter distinguishes an empty issue from completed subtasks', async ({
  page
}) => {
  const state = await shell(page, 'light')
  state.records = [state.seed]
  state.preferences.outstanding_only = true
  state.subtasks = state.subtasks.filter((task) => task.completed)
  await page.goto('/app/jira?jira_tab=watcher')
  await page.getByRole('button', { name: 'Details', exact: true }).click()
  await expect(page.getByText('All subtasks are complete')).toBeVisible()
  state.subtasks = []
  await page.getByRole('button', { name: 'Refresh status' }).click()
  await expect(page.getByText('No subtasks on this issue')).toBeVisible()
  await expect(page.getByRole('checkbox', { name: 'Outstanding only' })).toHaveCount(0)
})

import { expect, test, type Page } from '@playwright/test'

const documentId = '00000000-0000-4000-8000-000000000079'
const reviewId = '00000000-0000-4000-8000-000000000049'
const root = '/api/projects/ozgur/compliance-documents/'
const register = '/compdocs/ozgur'
const document = {
  id: documentId,
  version: 1,
  document_name: 'Synthetic airworthiness report',
  project_slug: 'ozgur',
  document_no: 'TEST-79',
  status: 'unknown',
  cover_page: { number: 'TEST-COVER', issue: '1', version: 1 }
}
const empty = { count: 0, results: [], next: null, previous: null }
type Persona = 'owner' | 'reviewer' | 'operator'

async function syntheticSession(page: Page, persona: Persona) {
  const workspace = persona === 'owner' ? 'ownership' : 'reviews'
  const label = persona === 'owner' ? 'Open your document: ' : 'Open assigned review: '
  const task = {
    label: label + document.document_name,
    path: `${register}?document=${documentId}&workspace=${workspace}`
  }
  await page.route('**/api/**', async (route) => {
    const { pathname: path, searchParams } = new URL(route.request().url())
    let json: unknown = empty
    if (path === '/api/session/')
      json = {
        state: 'authenticated',
        user: {
          id: 17,
          username: `pilot-${persona}`,
          is_active: true,
          is_staff: persona === 'operator',
          is_superuser: persona === 'operator',
          permissions: [],
          group_details: []
        }
      }
    else if (path === '/api/users/preferences/')
      json = { theme: 'light', language: 'en', has_particles: false }
    else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    else if (path === '/api/projects/')
      json = [
        {
          slug: 'ozgur',
          name: 'OZGUR',
          capabilities: ['compliance'],
          roles: {
            compliance: persona === 'owner' ? 'editor' : 'viewer',
            organization: null,
            jira: null
          }
        }
      ]
    else if (path === '/api/attention/')
      json = {
        generated_at: '2026-11-24T09:00:00Z',
        items: [],
        summary: { total: 0, warning: 0, critical: 0 },
        first_task:
          searchParams.get('first_task') === 'true' && persona !== 'operator' ? task : null
      }
    else if (path === '/api/integrations/') json = { integrations: [] }
    else if (path === root + 'fields/')
      json = {
        schema_version: 5,
        project: 'ozgur',
        fields: [
          {
            key: 'document_name',
            label: 'Document Name',
            required: true,
            read_only: false,
            filter_kind: 'text',
            sortable: true
          }
        ]
      }
    else if (path === root) json = { ...empty, count: 1, results: [document] }
    else if (path === root + documentId + '/') json = document
    else if (path === root + documentId + '/work/')
      json = {
        owner: 17,
        owner_username: 'pilot-owner',
        owner_group: null,
        owner_group_name: '',
        version: 1,
        next_action_due_date: null
      }
    else if (path === root + documentId + '/reviews/')
      json = {
        ...empty,
        count: 1,
        results: [
          {
            id: reviewId,
            kind: 'review',
            status: 'pending',
            assignee: 17,
            assignee_username: 'pilot-reviewer',
            due_date: null,
            request_note: 'Review the evidence for TEST-79.',
            decision_note: '',
            requested_by_username: 'sample-owner',
            decided_by_username: '',
            source_version: 1,
            created_at: '2026-11-24T09:00:00Z',
            allowed_actions: { approve: true, request_changes: true, cancel: false }
          }
        ]
      }
    await route.fulfill({ json })
  })
  return task
}

for (const persona of ['owner', 'reviewer'] as const) {
  test(`first session reaches the assigned ${persona} task`, async ({ page }, info) => {
    const task = await syntheticSession(page, persona)
    await page.goto('/app/home')
    const entry = page.getByRole('button', { name: task.label, exact: true })
    await expect(entry).toBeVisible()
    // Browser monotonic time starts at the first navigation of this fresh, authenticated context.
    const entryReadyMs = await page.evaluate(() => performance.now())
    await entry.click()
    await expect(page).toHaveURL(
      (u) =>
        u.pathname === '/app' + register &&
        u.searchParams.get('document') === documentId &&
        u.searchParams.get('workspace') === (persona === 'owner' ? 'ownership' : 'reviews')
    )
    const drawer = page.locator('.n-drawer-content')
    await expect(drawer.getByText(document.document_name, { exact: true })).toBeVisible()
    if (persona === 'owner') {
      await expect(drawer.getByText('pilot-owner', { exact: true })).toBeVisible()
      await expect(drawer.getByRole('button', { name: 'Save ownership' })).toBeEnabled()
    } else {
      await expect(
        drawer.getByText('Review the evidence for TEST-79.', { exact: true })
      ).toBeVisible()
      await expect(drawer.getByRole('button', { name: 'Approve', exact: true })).toBeEnabled()
    }
    const taskReadyMs = await page.evaluate(() => performance.now())
    const sample = {
      persona,
      entryReadyMs: Math.round(entryReadyMs),
      taskReadyMs: Math.round(taskReadyMs),
      entryToTaskMs: Math.round(taskReadyMs - entryReadyMs),
      actions: 1
    }
    await info.attach('synthetic-first-session.json', {
      body: JSON.stringify(sample),
      contentType: 'application/json'
    })
    console.log('Synthetic first session', JSON.stringify(sample))
  })
}

test('keyboard traverses and scrolls the command list with its active option exposed to Chromium', async ({
  page,
  context
}) => {
  await syntheticSession(page, 'operator')
  await page.setViewportSize({ width: 390, height: 720 })
  await page.goto('/app/home')
  await expect(page.getByRole('button', { name: 'Quick command' })).toBeVisible()
  await page.keyboard.press('Control+k')
  const search = page.getByRole('combobox', { name: 'Search application commands' })
  const list = page.getByRole('listbox')
  const options = list.getByRole('option')
  await expect(search).toBeFocused()
  const length = await options.count()
  expect(length).toBeGreaterThanOrEqual(8)
  expect(await list.evaluate((node) => node.scrollHeight > node.clientHeight)).toBe(true)
  const cdp = await context.newCDPSession(page)
  await cdp.send('Accessibility.enable')
  for (let i = 0; i < length; i++) {
    if (i) await search.press('ArrowDown')
    const selected = list.getByRole('option', { selected: true })
    await expect(selected).toHaveCount(1)
    await expect(search).toHaveAttribute(
      'aria-activedescendant',
      (await options.nth(i).getAttribute('id'))!
    )
    await expect(search).toBeFocused()
    await expect
      .poll(async () => {
        const { nodes } = await cdp.send('Accessibility.getFullAXTree')
        const input = nodes.find(
          (node) =>
            node.role?.value === 'combobox' && node.name?.value === 'Search application commands'
        )
        const activeId = input?.properties?.find((p) => p.name === 'activedescendant')?.value
          .relatedNodes?.[0]?.backendDOMNodeId
        const active = nodes.find(
          (node) => node.role?.value === 'option' && node.backendDOMNodeId === activeId
        )
        return (
          active?.properties?.some((p) => p.name === 'selected' && p.value.value === true) &&
          active.name?.value
        )
      })
      .toBe(await selected.innerText().then((s) => s.replace(/\s+/g, ' ').trim()))
    await expect
      .poll(() =>
        selected.evaluate((node) => {
          const viewport = node.closest('[role=listbox]')!.getBoundingClientRect()
          const row = node.getBoundingClientRect()
          return row.top >= viewport.top - 1 && row.bottom <= viewport.bottom + 1
        })
      )
      .toBe(true)
  }
  expect(await list.evaluate((node) => node.scrollTop)).toBeGreaterThan(0)
  await search.press('ArrowDown')
  await expect(options.first()).toHaveAttribute('aria-selected', 'true')
  await search.press('ArrowUp')
  await expect(options.last()).toHaveAttribute('aria-selected', 'true')
  await search.press('Escape')
  await expect(list).not.toBeVisible()
  await cdp.detach()
})

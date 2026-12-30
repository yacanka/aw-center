import { expect, test, type Page } from '@playwright/test'

const documentId = '00000000-0000-4000-8000-000000000079'
const followId = '00000000-0000-4000-8000-000000000049'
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
type Persona = 'viewer' | 'editor' | 'operator' | 'dashboard'

async function syntheticSession(page: Page, persona: Persona) {
  let following = persona !== 'operator'
  const checks: { number: string; provider: string; manual: boolean }[] = []
  const attention = {
    id: 'revision-1',
    kind: 'compliance_revision',
    severity: 'warning',
    title: 'Revision mismatch',
    detail: 'TEST-79 · DocProof issue 2',
    guidance: 'Compare the document revisions.',
    action_label: 'Open document',
    action_path: `${register}?document=${documentId}&workspace=tracking`,
    occurred_at: '2026-11-24T09:00:00Z'
  }
  await page.route('**/api/**', async (route) => {
    const { pathname: path } = new URL(route.request().url())
    let json: unknown = empty
    if (path === '/api/session/')
      json = {
        state: 'authenticated',
        user: {
          id: 17,
          username: `pilot-${persona}`,
          is_active: true,
          dashboard_only: persona === 'dashboard',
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
          capabilities: ['certification', 'office', 'doors', 'docproof', 'teamcenter'],
          roles: {
            compliance: persona === 'editor' ? 'editor' : 'viewer',
            organization: null,
            jira: null
          }
        }
      ]
    else if (path === '/api/attention/') {
      const items = following && checks.length ? [attention] : []
      json = {
        generated_at: '2026-11-24T09:00:00Z',
        items,
        summary: { total: items.length, warning: items.length, critical: 0 }
      }
    } else if (path === '/api/compliance/follows/') {
      json = following
        ? {
            ...empty,
            count: 1,
            results: [
              {
                id: followId,
                document_id: documentId,
                project: 'ozgur',
                can_integrate: true,
                issue_check_providers: ['docproof', 'teamcenter'],
                document_no: document.document_no,
                cover_page_no: document.cover_page.number
              }
            ]
          }
        : empty
    } else if (path === '/api/compliance/follows/check/') {
      const payload = route.request().postDataJSON()
      checks.push(payload)
      json = {
        number: payload.number,
        issue: '2',
        in_work: [],
        checked_at: '2026-11-24T09:00:00Z',
        error: null
      }
    } else if (path === '/api/integrations/') json = { integrations: [] }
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
    else if (path === root + documentId + '/follow/') {
      if (route.request().method() === 'DELETE') {
        following = false
        return route.fulfill({ status: 204 })
      }
      if (route.request().method() === 'PUT') following = true
      json = { following }
    }
    await route.fulfill({ json })
  })
  return { attention, checks }
}

for (const persona of ['viewer', 'editor'] as const) {
  test(`revision alerts open personal tracking for ${persona}`, async ({ page }) => {
    const { attention, checks } = await syntheticSession(page, persona)
    await page.goto('/app/home')
    await page.getByRole('button', { name: 'Recent', exact: true }).click()
    const recent = page.getByRole('dialog', { name: 'Recent activity' })
    const entry = recent.getByRole('button', { name: attention.action_label, exact: true })
    await expect(entry).toBeVisible()
    expect(checks.map((row) => [row.number, row.provider, row.manual]).sort()).toEqual([
      ['TEST-79', 'docproof', false],
      ['TEST-79', 'teamcenter', false],
      ['TEST-COVER', 'docproof', false],
      ['TEST-COVER', 'teamcenter', false]
    ])
    await entry.click()
    await expect(page).toHaveURL('/app' + attention.action_path)
    const drawer = page.locator('.n-drawer-content')
    await expect(drawer.getByText(document.document_name, { exact: true })).toBeVisible()
    await expect(drawer.getByText('Ownership', { exact: true })).toHaveCount(0)
    await expect(drawer.getByText('Review & Approval', { exact: true })).toHaveCount(0)
    await drawer.getByRole('button', { name: 'Unfollow', exact: true }).click()
    await drawer.getByRole('button', { name: 'Follow', exact: true }).click()
    await expect(drawer.getByRole('button', { name: 'Unfollow', exact: true })).toBeEnabled()
    await expect.poll(() => checks.length).toBe(8)
  })
}

test('dashboard-only accounts skip all follow endpoints even on tracking links', async ({
  page
}) => {
  const requests: string[] = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (path.includes('/compliance/follows/') || path.endsWith('/follow/')) requests.push(path)
  })
  const { attention } = await syntheticSession(page, 'dashboard')
  await page.goto('/app' + attention.action_path)
  const drawer = page.locator('.n-drawer-content')
  await expect(drawer.getByText(document.document_name, { exact: true })).toBeVisible()
  await expect(drawer.getByText('Quick actions', { exact: true })).toBeVisible()
  await expect(drawer.getByText('Tracking & Alerts', { exact: true })).toHaveCount(0)
  expect(requests).toEqual([])
})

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

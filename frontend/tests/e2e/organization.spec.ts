import { expect, test, type Page } from '@playwright/test'

const person = {
  id: 2,
  person_id: 'A12001',
  name: 'Deniz Kaya',
  email: 'deniz@example.test',
  version: 3
}
const panel = {
  id: 7,
  name: 'Flight systems',
  discipline: 'Avionics',
  ata: '23',
  ata_chapters: [{ id: 8, ata: '23', discipline: 'Avionics' }]
}

async function organizationApi(
  page: Page,
  theme: string,
  access: 'manager' | 'visitor' | 'admin' = 'manager'
) {
  const admin = access === 'admin'
  const manages = access !== 'visitor'
  const project = (slug: string, role: string) => ({
    name: slug.toUpperCase(),
    slug,
    capabilities: ['organization'],
    roles: { jira: null, compliance: null, organization: role }
  })
  const collection = (results: unknown[]) => ({
    count: results.length,
    results,
    next: null,
    previous: null
  })
  await page.route('**/api/**', (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    let data: unknown = collection([])
    if (path === '/api/session/')
      data = {
        state: 'authenticated',
        user: {
          id: 1,
          username: 'lead',
          is_active: true,
          is_staff: admin,
          permissions: manages
            ? [
                {
                  codename: admin ? 'manage_project_roles' : 'manage_people_directory',
                  content_type: { app_label: 'orgs' }
                }
              ]
            : []
        }
      }
    else if (path === '/api/projects/')
      data = access === 'manager' ? [project('alpha', 'manager'), project('beta', 'viewer')] : []
    else if (path === '/api/organization/directory/')
      data = {
        can_manage: manages,
        projects: [
          {
            slug: 'alpha',
            name: 'ALPHA',
            can_manage: manages,
            can_manage_people: manages,
            can_manage_access: admin
          },
          {
            slug: 'beta',
            name: 'BETA',
            can_manage: admin,
            can_manage_people: admin,
            can_manage_access: admin
          }
        ],
        results: [
          {
            id: 14,
            name: person.name,
            email: person.email,
            project: 'beta',
            project_name: 'BETA',
            panel: panel.id,
            panel_name: panel.name,
            panel_ata: '23',
            ata_chapter: 8,
            responsibility_role: 'CVE'
          },
          {
            id: 15,
            name: 'Second contact',
            email: 'second@example.test',
            project: 'alpha',
            project_name: 'ALPHA',
            panel: null,
            panel_name: '',
            panel_ata: '',
            ata_chapter: null,
            responsibility_role: 'AS'
          }
        ]
      }
    else if (path === '/api/users/preferences/') data = { theme, has_particles: false }
    else if (path.endsWith('/people/'))
      data = collection(
        url.searchParams.get('search') === 'missing'
          ? []
          : [admin ? { ...person, user_id: 9, username: 'engineer' } : person]
      )
    else if (path.endsWith('/permissions/')) {
      const grant =
        route.request().method() === 'PUT'
          ? route.request().postDataJSON()
          : { user_id: 9, group_id: null, permissions: ['edit'] }
      data = {
        users: [{ id: 9, name: 'Test engineer', username: 'engineer' }],
        groups: [{ id: 5, name: 'Test group' }],
        automatic: [9],
        inherited: { 9: ['add'] },
        grants: [{ ...grant, version: 2 }]
      }
    } else if (path.endsWith('/people/2/account/'))
      data = {
        projects: [
          { slug: 'alpha', name: 'ALPHA', personal: ['edit'], group: ['add'] },
          { slug: 'beta', name: 'BETA', personal: [], group: ['integrate'] }
        ]
      }
    else if (path.endsWith('/mail-settings/'))
      data =
        route.request().method() === 'PUT'
          ? route.request().postDataJSON()
          : {
              version: 5,
              config: {
                to_roles: ['CVE'],
                cc_roles: [],
                normal: { subject: 'Normal {project}', body: 'Please review {document_name}' },
                overdue: { subject: 'Late {document_no}', body: 'Due {target_date}' }
              }
            }
    else if (path.endsWith('/people/2/assignments/'))
      data = collection([
        {
          id: 14,
          project: 'beta',
          project_name: 'BETA',
          panel: 7,
          panel_name: panel.name,
          role: 'CVE'
        }
      ])
    else if (path.endsWith('/panels/'))
      data = collection([{ ...panel, project_slug: path.split('/')[3] }])
    else if (path.endsWith('/responsible-assignments/')) {
      const second = url.searchParams.get('page') === '2'
      data = {
        ...collection([
          {
            ...person,
            id: second ? 31 : 14,
            name: second ? 'Second page' : person.name,
            panel: 7,
            panel_name: panel.name,
            panel_ata: '23',
            responsibility_role: 'CVE'
          }
        ]),
        count: 13,
        next: second ? null : '?page=2'
      }
    }
    return route.fulfill({ json: data })
  })
}

test('the read-only directory does not grant access to the people or permissions APIs', async ({
  page
}) => {
  await organizationApi(page, 'light', 'visitor')
  const restricted: string[] = []
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname
    if (path.startsWith('/api/projects/') && path.includes('/organization/')) restricted.push(path)
  })
  await page.goto('/app/organization')
  await expect(page.getByText('Access denied', { exact: true })).toBeVisible()
  expect(restricted).toEqual([])
})

test('a manager can assign a directory person to a project without creating a panel', async ({
  page
}) => {
  await organizationApi(page, 'dark')
  await page.route('**/organization/panels/**', (route) =>
    route.fulfill({ json: { count: 0, results: [], next: null, previous: null } })
  )
  await page.goto('/app/organization')
  await page.getByRole('button', { name: 'ALPHA', exact: true }).click()
  await page.getByRole('button', { name: 'View assignments' }).click()
  await page.getByRole('button', { name: 'New assignment' }).click()
  const editor = page.getByRole('dialog').last()
  await expect(editor).toContainText('Project-wide')
  await editor.getByLabel('Assignment role', { exact: true }).click()
  await page.locator('.n-base-select-option').getByText('IPT', { exact: true }).click()
  const created = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith('/alpha/organization/responsible-assignments/')
  )
  await editor.getByRole('button', { name: 'Save', exact: true }).click()
  expect((await created).postDataJSON()).toEqual({
    person_id: person.person_id,
    responsibility_role: 'IPT',
    panel: null,
    ata_chapter: null
  })
})

for (const theme of ['light', 'dark'])
  for (const width of [390, 1440]) {
    test(`organization directories and project roles in ${theme} at ${width}px`, async ({
      page
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 })
      await organizationApi(page, theme)
      await page.addInitScript(() => localStorage.setItem('orgActiveTab', 'project'))
      await page.goto('/app/organization')
      await expect(page.getByRole('heading', { name: 'People' })).toHaveCount(0)
      await page.getByRole('button', { name: 'ALPHA', exact: true }).click()
      const section = (name: string) => page.locator('label').getByText(name, { exact: true })
      await expect(page.getByRole('heading', { name: 'People' })).toBeVisible()
      await expect(page.getByText(person.name, { exact: true })).toBeVisible()
      await expect(page.getByRole('radio', { name: 'Projects', exact: true })).toHaveCount(0)
      await expect(page.getByRole('radio', { name: 'Permissions' })).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Account', exact: true })).toHaveCount(0)
      await page.getByRole('textbox', { name: 'Find people' }).fill('missing')
      await expect(page.getByText('No people match your search.')).toBeVisible()
      await page.getByRole('textbox', { name: 'Find people' }).fill('')
      await expect(page.getByText(person.name, { exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'Edit', exact: true }).click()
      await expect(page.getByRole('dialog')).toContainText('Edit person')
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await section('Panels').click()
      await expect(page.getByText('Avionics', { exact: true })).toHaveCount(0)
      await page.getByRole('textbox', { name: 'Find panels' }).fill('Avionics')
      await expect(page.getByText('No panels match your search.')).toBeVisible()
      await page.getByRole('textbox', { name: 'Find panels' }).fill('23')
      await expect(page.getByText(panel.name, { exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'Edit', exact: true }).click()
      await expect(
        page.getByRole('dialog').getByPlaceholder('ATA chapter', { exact: true })
      ).toHaveValue('23')
      await expect(page.getByRole('dialog').getByText(/discipline/i)).toHaveCount(0)
      await expect(
        page.getByRole('dialog').getByRole('textbox', { name: /discipline/i })
      ).toHaveCount(0)
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await section('Responsibles').click()
      await page.getByRole('button', { name: 'New assignment' }).click()
      await expect(page.getByRole('dialog')).toContainText('ATA scope')
      await expect(page.getByRole('dialog')).toContainText(panel.name)
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await section('People').click()
      await page.getByRole('button', { name: 'View assignments' }).click()
      await page.getByRole('button', { name: 'New assignment' }).click()
      await expect(
        page.getByRole('dialog').last().getByPlaceholder('Search People by ID, name, or email')
      ).toHaveValue(person.name)
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await page.getByRole('button', { name: 'BETA · Flight systems' }).click()
      await expect(page.getByRole('radio', { name: 'Responsibles' })).toBeChecked()
      await expect(page.getByRole('button', { name: 'New assignment' })).toHaveCount(0)
      await expect(page.getByText(person.name, { exact: true })).toBeVisible()
      const next = page.waitForRequest(
        (r) =>
          r.url().includes('/beta/organization/responsible-assignments/') &&
          new URL(r.url()).searchParams.get('panel_id') === '7' &&
          new URL(r.url()).searchParams.get('page') === '2'
      )
      await page.locator('.n-pagination').getByText('2', { exact: true }).click()
      await next
      await expect(page.getByText('Second page')).toBeVisible()
      await expect(page.getByRole('button', { name: 'Edit', exact: true })).toHaveCount(0)
      await page.screenshot({
        path: testInfo.outputPath('organization.png'),
        animations: 'disabled'
      })
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width
      )
    })
  }

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 390]
] as const) {
  test(`read-only contacts without project roles at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await organizationApi(page, theme, 'visitor')
    const writes: string[] = []
    page.on('request', (request) => {
      if (request.url().includes('/organization/') && request.method() !== 'GET')
        writes.push(request.method())
    })
    await page.goto('/app/contacts')
    await expect(page.getByText(person.email, { exact: true })).toBeVisible()
    await expect(page.getByText('Project-wide', { exact: true })).toBeVisible()
    await expect(page.getByText(person.person_id)).toHaveCount(0)
    await expect(
      page.getByRole('button', { name: /Edit|Delete|New assignment|Account$/ })
    ).toHaveCount(0)
    await page.getByRole('textbox', { name: 'Find contacts' }).fill('flight ATA 23')
    await expect(page.getByText('Second contact')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Copy email for ' + person.name })).toBeVisible()
    await page.getByRole('textbox', { name: 'Find contacts' }).fill('missing')
    await expect(page.getByText('No contacts match these filters.')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width
    )
    expect(writes).toEqual([])
  })

  test(`delegated administration without a catalog role at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await organizationApi(page, theme, 'admin')
    await page.goto('/app/organization')
    await page.getByRole('button', { name: 'ALPHA', exact: true }).click()
    await page.getByRole('button', { name: 'Account', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Unlink account' }).click()
    await expect(dialog).toContainText('Group permissions retained: Integrate')
    await expect(dialog).toContainText('will lose automatic read')
    const unlink = page.waitForRequest(
      (r) => r.method() === 'POST' && r.url().endsWith('/people/2/account/')
    )
    await dialog.getByRole('button', { name: 'Confirm unlink' }).click()
    expect((await unlink).postDataJSON()).toEqual({
      version: 3,
      user_id: null,
      reviewed_projects: [
        { slug: 'alpha', name: 'ALPHA', personal: ['edit'], group: ['add'] },
        { slug: 'beta', name: 'BETA', personal: [], group: ['integrate'] }
      ]
    })
    const section = (name: string) => page.locator('label').getByText(name, { exact: true })
    await section('Permissions').click()
    await page.getByLabel('Permission account', { exact: true }).click()
    await page.getByText('Test engineer · @engineer', { exact: true }).click()
    await expect(page.getByText('Effective permissions: Read, Edit, Add')).toBeVisible()
    await page.getByRole('checkbox', { name: 'Edit', exact: true }).click()
    await page.getByRole('checkbox', { name: 'Integrate', exact: true }).click()
    await expect(
      page.getByText('Effective permissions after saving: Read, Add, Integrate')
    ).toBeVisible()
    const update = page.waitForRequest(
      (r) => r.method() === 'PUT' && r.url().endsWith('/permissions/')
    )
    await page.getByRole('button', { name: 'Save permissions' }).click()
    expect((await update).postDataJSON()).toEqual({
      version: 2,
      user_id: 9,
      permissions: ['integrate']
    })
    await section('Group').click()
    await page.getByLabel('Permission group', { exact: true }).click()
    await page.getByText('Test group', { exact: true }).click()
    await page.getByRole('checkbox', { name: 'Delete', exact: true }).click()
    const group = page.waitForRequest(
      (r) => r.method() === 'PUT' && r.url().endsWith('/permissions/')
    )
    await page.getByRole('button', { name: 'Save permissions' }).click()
    expect((await group).postDataJSON()).toEqual({
      version: 0,
      group_id: 5,
      permissions: ['delete']
    })
    await section('Email').click()
    await expect(page.getByText('Normal ALPHA', { exact: true })).toBeVisible()
    await section('Overdue').click()
    const subject = page.getByRole('textbox', { name: 'Email subject' })
    await subject.fill('{unsupported}')
    const save = page.getByRole('button', { name: 'Save email settings' })
    await expect(save).toBeDisabled()
    await subject.fill('Late {company}')
    await expect(page.getByText('Late Example Aviation', { exact: true })).toBeVisible()
    const mail = page.waitForRequest(
      (r) => r.method() === 'PUT' && r.url().endsWith('/mail-settings/')
    )
    await save.click()
    expect((await mail).postDataJSON()).toMatchObject({
      version: 5,
      config: {
        to_roles: ['CVE'],
        cc_roles: [],
        normal: { subject: 'Normal {project}' },
        overdue: { subject: 'Late {company}' }
      }
    })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width
    )
  })
}

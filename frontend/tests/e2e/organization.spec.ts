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
    if (
      path.startsWith('/api/organization/people/') ||
      /\/api\/projects\/.+\/organization\//.test(path)
    )
      restricted.push(path)
  })
  await page.goto('/app/organization')
  await expect(page.getByText('Access denied', { exact: true })).toBeVisible()
  expect(restricted).toEqual([])
})

test('searches the accessible projects and restores the last used project as a shortcut', async ({
  page
}) => {
  await organizationApi(page, 'dark')
  const peopleRequest = page.waitForRequest(
    (request) => new URL(request.url()).pathname === '/api/organization/people/'
  )
  await page.goto('/app/organization')
  await peopleRequest
  const people = page.getByRole('table', { name: 'People directory' })
  const projectSection = page.locator('label').getByText('Project organization', { exact: true })
  const search = page.getByRole('textbox', { name: 'Find a project' })
  const beta = page.getByRole('button', { name: 'BETA', exact: true })
  await expect(people).toBeVisible()
  await expect(search).toHaveCount(0)
  await expect(page.getByRole('textbox', { name: 'Organization project' })).toHaveCount(0)
  await projectSection.click()
  await expect(search).toBeVisible()
  await search.fill('unavailable')
  await expect(page.getByText('No matching projects.')).toBeVisible()
  await search.fill('  bet  ')
  await expect(page.getByRole('button', { name: 'ALPHA', exact: true })).toHaveCount(0)
  await beta.click()
  await expect(page.getByRole('heading', { name: 'Responsibles', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'New assignment' })).toHaveCount(0)
  await expect(people).toHaveCount(0)
  await page.reload()
  await expect(people).toBeVisible()
  await projectSection.click()
  const recent = page.getByRole('button', { name: 'BETA Last used project', exact: true })
  await expect(recent).toBeVisible()
  await expect(beta).toHaveCount(0)
  await recent.click()
  await expect(page.getByRole('heading', { name: 'Responsibles', exact: true })).toBeVisible()

  const switcher = page.getByRole('textbox', { name: 'Organization project' })
  await switcher.fill('alp')
  await switcher.press('ArrowDown')
  await switcher.press('Enter')
  await expect(page.getByRole('button', { name: 'New assignment' })).toBeVisible()
})

test('a manager can assign a directory person to a project without creating a panel', async ({
  page
}) => {
  await organizationApi(page, 'dark')
  await page.route('**/organization/panels/**', (route) =>
    route.fulfill({ json: { count: 0, results: [], next: null, previous: null } })
  )
  await page.goto('/app/organization')
  await page.getByRole('button', { name: 'View assignments' }).click()
  await page.getByRole('button', { name: 'New assignment' }).click()
  const editor = page.getByRole('dialog').last()
  await expect(editor).toContainText('Project-wide')
  await expect(editor.locator('.n-form-item-label')).toHaveText([
    'Panel (optional)',
    'ATA scope',
    /^Role\s*\*$/,
    /^Person\s*\*$/
  ])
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

for (const [width, theme] of [
  [1440, 'dark'],
  [390, 'light']
] as const) {
  test(`people workbook import separates file selection and review in ${theme} at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await organizationApi(page, theme)
    const writes: string[] = []
    await page.route('**/api/organization/people/import/', (route) => {
      const multipart = route.request().postData() ?? ''
      const preview = multipart.includes('name="preview"')
      writes.push(preview ? 'preview' : 'import')
      return route.fulfill({
        json: {
          detail: 'People directory import completed.',
          code: preview ? 'PEOPLE_IMPORT_PREVIEW' : 'PEOPLE_IMPORT_COMPLETED',
          accepted_count: 1,
          rejected_count: 0,
          rejected: []
        }
      })
    })
    await page.goto('/app/organization')
    const importPeople = page.getByRole('button', { name: 'Import people', exact: true })
    await importPeople.click()
    const dialog = page.getByRole('dialog', { name: 'Import shared people directory' })
    const dropzone = dialog.locator('.people-upload-dropzone')
    const review = dialog.getByRole('button', { name: 'Upload and review' })
    const cancel = dialog.getByRole('button', { name: 'Cancel', exact: true })
    await expect(review).toBeDisabled()
    await expect(review).toBeInViewport({ ratio: 1 })
    const dropBounds = (await dropzone.boundingBox())!
    const reviewBounds = (await review.boundingBox())!
    expect(reviewBounds.y).toBeGreaterThan(dropBounds.y + dropBounds.height)
    expect(reviewBounds.x).toBeGreaterThan((await cancel.boundingBox())!.x)
    await cancel.click()
    await expect(dialog).toBeHidden()
    await importPeople.click()

    const chooser = page.waitForEvent('filechooser')
    await dialog.getByRole('button', { name: 'Choose file', exact: true }).press('Enter')
    await (
      await chooser
    ).setFiles({
      name: 'people.xlsx',
      mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      buffer: Buffer.from('synthetic workbook')
    })
    await expect(dropzone.getByText('people.xlsx')).toBeVisible()

    await dropzone.evaluate((target) => {
      const file = new File(['replacement workbook'], 'replacement.xlsx')
      const event = new Event('drop', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'dataTransfer', {
        value: {
          items: [
            {
              webkitGetAsEntry: () => ({
                isFile: true,
                fullPath: '/replacement.xlsx',
                file: (receive: (value: File) => void) => receive(file)
              })
            }
          ]
        }
      })
      target.dispatchEvent(event)
    })
    await expect(dropzone.getByText('replacement.xlsx')).toBeVisible()
    expect(writes).toEqual([])
    await review.click()
    await expect(dialog.getByText('1 accepted · 0 rejected.', { exact: false })).toBeVisible()
    expect(writes).toEqual(['preview'])
    await dialog.getByRole('button', { name: 'Import accepted rows' }).click()
    await expect(dialog).toBeHidden()
    expect(writes).toEqual(['preview', 'import'])
  })
}

for (const theme of ['light', 'dark'])
  for (const width of [390, 1440]) {
    test(`organization directories and project roles in ${theme} at ${width}px`, async ({
      page
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 })
      await organizationApi(page, theme)
      await page.goto('/app/organization')
      const section = (name: string) => page.locator('label').getByText(name, { exact: true })
      await expect(page.getByRole('heading', { name: 'Shared people directory' })).toBeVisible()
      const peopleTable = page.getByRole('table', { name: 'People directory' })
      await expect(peopleTable.getByRole('columnheader')).toHaveText(['Person', 'Email', 'Actions'])
      const directoryBounds = (await page.locator('.people-directory').boundingBox())!
      await expect(page.getByText(person.name, { exact: true })).toBeVisible()
      await expect(page.getByRole('radio', { name: 'People directory', exact: true })).toBeChecked()
      await expect(page.getByRole('radio', { name: 'Responsibles' })).toHaveCount(0)
      await expect(page.getByRole('radio', { name: 'Permissions' })).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Account', exact: true })).toHaveCount(0)
      await page.getByRole('textbox', { name: 'Find people' }).fill('missing')
      await expect(page.getByText('No people match your search.')).toBeVisible()
      await page.getByRole('textbox', { name: 'Find people' }).fill('')
      await expect(page.getByText(person.name, { exact: true })).toBeVisible()
      await page.getByRole('button', { name: `More actions for ${person.name}` }).press('Enter')
      const personActions = page.getByRole('menu', { name: `More actions for ${person.name}` })
      await expect(personActions.getByRole('menuitem')).toHaveText(['Edit', 'Delete'])
      await personActions.getByRole('menuitem', { name: 'Edit' }).click()
      await expect(page.getByRole('dialog')).toContainText('Edit person')
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await section('Project organization').click()
      const picker = page.locator('.organization-projects')
      await expect(picker.getByRole('textbox', { name: 'Find a project' })).toBeVisible()
      const pickerBounds = (await picker.boundingBox())!
      expect(directoryBounds.width).toBeCloseTo(pickerBounds.width, 0)
      expect(directoryBounds.x).toBeCloseTo(pickerBounds.x, 0)
      await page.getByRole('button', { name: 'ALPHA', exact: true }).click()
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
      await section('People directory').click()
      await page.getByRole('button', { name: 'View assignments' }).click()
      await page.getByRole('button', { name: 'New assignment' }).click()
      await expect(
        page.getByRole('dialog').last().getByPlaceholder('Search People by ID, name, or email')
      ).toHaveValue(person.name)
      await page.getByRole('button', { name: 'Cancel', exact: true }).click()
      await section('People directory').click()
      await page.getByRole('button', { name: 'View assignments' }).click()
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
    await page.getByRole('button', { name: `More actions for ${person.name}` }).click()
    await page.getByRole('menuitem', { name: 'Account', exact: true }).click()
    await page.getByRole('button', { name: 'ALPHA', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Unlink account' }).click()
    await expect(dialog).toContainText('Group permissions retained: Integrate')
    await expect(dialog).toContainText('will lose automatic read')
    const unlink = page.waitForRequest(
      (r) => r.method() === 'POST' && r.url().endsWith('/alpha/organization/people/2/account/')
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
    await expect(dialog).toBeHidden()
    await section('Project organization').click()
    const tabs = page.getByRole('radiogroup', { name: 'Organization section' })
    const switcher = page.locator('.organization-project-select')
    const toolbar = page.locator('.organization-toolbar')
    await expect(tabs.getByRole('radio')).toHaveCount(4)
    await expect(toolbar.getByText('Project', { exact: true })).toHaveCount(0)
    await expect(switcher.getByText('ALPHA', { exact: true })).toBeVisible()
    const inactiveTab = await tabs
      .locator('label')
      .last()
      .evaluate((tab) => {
        const style = getComputedStyle(tab)
        return { background: style.backgroundColor, border: style.borderTopColor }
      })
    await expect(switcher.locator('.n-base-selection-label')).toHaveCSS(
      'background-color',
      inactiveTab.background
    )
    await expect(switcher.locator('.n-base-selection__border')).toHaveCSS(
      'border-top-color',
      inactiveTab.border
    )
    const tabsBox = (await tabs.boundingBox())!
    const switcherBox = (await switcher.boundingBox())!
    const toolbarBox = (await toolbar.boundingBox())!
    expect(switcherBox.x + switcherBox.width).toBeCloseTo(toolbarBox.x + toolbarBox.width, 0)
    if (width === 1440) {
      expect(switcherBox.x).toBeGreaterThan(tabsBox.x + tabsBox.width)
      expect(switcherBox.y + switcherBox.height / 2).toBeCloseTo(tabsBox.y + tabsBox.height / 2, 0)
      expect(switcherBox.height).toBeCloseTo(tabsBox.height, 0)
    } else {
      expect(switcherBox.y).toBeGreaterThanOrEqual(tabsBox.y + tabsBox.height)
    }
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

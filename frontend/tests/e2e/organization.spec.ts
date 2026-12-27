import { expect, test, type Page } from '@playwright/test'

const person = { id: 2, person_id: 'A12001', name: 'Deniz Kaya', email: 'deniz@example.test' }
const panel = {
  id: 7,
  name: 'Flight systems',
  discipline: 'Avionics',
  ata: '23',
  ata_chapters: [{ id: 8, ata: '23', discipline: 'Avionics' }]
}

async function organizationApi(page: Page, theme: string) {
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
          permissions: [
            { codename: 'manage_people_directory', content_type: { app_label: 'orgs' } }
          ]
        }
      }
    else if (path === '/api/projects/')
      data = [project('alpha', 'manager'), project('beta', 'viewer')]
    else if (path === '/api/users/preferences/') data = { theme, has_particles: false }
    else if (path.endsWith('/people/'))
      data = collection(url.searchParams.get('search') === 'missing' ? [] : [person])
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

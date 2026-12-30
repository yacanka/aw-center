import { expect, test } from '@playwright/test'

const id = '00000000-0000-4000-8000-000000000179'
const base = '/api/projects/sample/compliance-documents/'
const register = '/compdocs/sample'
const draft = {
  to: ['contact@example.test'],
  cc: ['copy@example.test'],
  subject: 'Örnek & deneme #1',
  body: 'Merhaba,\n\nBelge durumu nedir?',
  overdue: true,
  warnings: ['Panel · CVE için sorumlu bulunamadı.']
}

for (const [width, theme] of [
  [1440, 'light'],
  [390, 'dark']
] as const) {
  test(
    'viewer can prepare a document email from both entry points at ' + width,
    async ({ page }) => {
      await page.setViewportSize({ width, height: 850 })
      const calls: string[] = []
      const document = {
        id,
        version: 1,
        project_slug: 'sample',
        document_name: 'Synthetic report',
        status: 'unknown',
        cover_page: { number: '', version: 1 }
      }
      await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        let json: unknown = { count: 0, results: [], next: null, previous: null }
        if (path === '/api/session/')
          json = {
            state: 'authenticated',
            user: {
              id: 17,
              username: 'viewer',
              is_active: true,
              is_staff: false,
              is_superuser: false,
              permissions: []
            }
          }
        else if (path === '/api/users/preferences/')
          json = { theme, language: 'tr', has_particles: false }
        else if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
        else if (path === '/api/projects/')
          json = [
            {
              slug: 'sample',
              name: 'Sample',
              capabilities: ['certification', 'office', 'doors'],
              roles: { compliance: 'viewer', organization: null, jira: null },
              compliance_permissions: ['read']
            }
          ]
        else if (path === '/api/attention/')
          json = {
            generated_at: '2026-11-24T09:00:00Z',
            summary: { total: 1, warning: 1, critical: 0 },
            items: [
              {
                id: 'overdue-1',
                kind: 'compliance_overdue',
                severity: 'warning',
                title: 'Overdue',
                detail: 'Synthetic report',
                guidance: 'Check status.',
                action_label: 'Open document',
                action_path: register + '?document=' + id,
                occurred_at: '2026-11-23T09:00:00Z',
                mail_target: { project: 'sample', document_id: id }
              }
            ]
          }
        else if (path === base + 'fields/')
          json = {
            schema_version: 5,
            project: 'sample',
            fields: [
              {
                key: 'document_name',
                label: 'Name',
                required: true,
                read_only: false,
                default_visible: true
              }
            ]
          }
        else if (path === base) json = { count: 1, results: [document], next: null, previous: null }
        else if (path === base + id + '/mail-draft/') {
          calls.push(route.request().method())
          json = calls.length === 1 ? draft : { ...draft, body: 'ğ'.repeat(400) }
        }
        await route.fulfill({ json })
      })
      await page.goto('/app/home')
      await page.getByRole('button', { name: 'Son etkinlikler', exact: true }).click()
      const recent = page.getByRole('dialog', { name: 'Son etkinlikler' })
      await recent.getByRole('button', { name: 'E-posta hazırla' }).click()
      const link = page.getByRole('link', { name: 'E-posta uygulamasında aç' })
      await expect(link).toBeVisible()
      const url = new URL((await link.getAttribute('href'))!)
      expect(url.protocol).toBe('mailto:')
      expect(url.pathname).toBe(draft.to[0])
      expect(url.searchParams.get('cc')).toBe(draft.cc[0])
      expect(url.searchParams.get('subject')).toBe(draft.subject)
      expect(url.searchParams.get('body')).toBe(draft.body.replaceAll('\n', '\r\n'))
      await expect(page.getByText(draft.warnings[0])).toBeVisible()
      await expect(page).toHaveURL('/app/home')
      await page.getByRole('button', { name: 'Kapat', exact: true }).click()
      await page.goto('/app' + register)
      const row = page.getByRole('row', { name: /Synthetic report/ })
      await row.click({ button: 'right' })
      await page.getByText('E-posta hazırla', { exact: true }).click()
      await expect(page.getByText(/bağlantı için çok uzun/)).toBeVisible()
      await expect(link).toHaveCount(0)
      await expect(page.getByRole('textbox', { name: 'Mesaj', exact: true })).toHaveValue(
        'ğ'.repeat(400)
      )
      const copied: string[] = []
      await page.exposeFunction('captureCopy', (value: string) => copied.push(value))
      await page.evaluate(() => {
        Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: Reflect.get(window, 'captureCopy') }
        })
      })
      for (const label of ['Kime', 'Bilgi (CC)', 'Konu', 'Mesaj'])
        await page.getByRole('button', { name: label + ' alanını kopyala' }).click()
      await expect
        .poll(() => copied)
        .toEqual([draft.to[0], draft.cc[0], draft.subject, 'ğ'.repeat(400)])
      await page.getByRole('button', { name: 'Kapat', exact: true }).click()
      await row.press('Shift+F10')
      await expect(page.getByText('E-posta hazırla', { exact: true })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByText('E-posta hazırla', { exact: true })).toHaveCount(0)
      expect(calls).toEqual(['GET', 'GET'])
    }
  )
}

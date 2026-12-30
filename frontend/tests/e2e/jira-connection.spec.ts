import { expect, test, type Page } from '@playwright/test'

async function shell(page: Page, theme = 'light') {
  await page.route('**/api/**', async (route) => {
    if (route.request().url().endsWith('/jira/projects/?availability=1'))
      return route.fulfill({ json: { jira: true, office: true } })
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.fallback()
    if (path === '/api/integrations/jira/session/') return route.fallback()
    if (path.startsWith('/api/releases/')) return route.fulfill({ status: 204 })
    let body: unknown = { count: 0, results: [] }
    if (path === '/api/session/')
      body = {
        state: 'authenticated',
        user: {
          id: 7,
          username: 'operator',
          is_staff: true,
          permissions: [
            { codename: 'use_jira_watcher', content_type: { app_label: 'integrations' } },
            { codename: 'use_jira_documents', content_type: { app_label: 'integrations' } }
          ],
          is_superuser: false,
          preferences: { theme, has_particles: false }
        }
      }
    else if (path === '/api/users/preferences/') body = { theme, has_particles: false }
    else if (path === '/api/integrations/')
      body = {
        integrations: [
          {
            id: 'jira',
            name: 'JIRA',
            status: 'ready',
            configured: true,
            capabilities: [],
            route: '/jira'
          }
        ]
      }
    else if (path === '/api/projects/')
      body = [
        {
          slug: 'hys',
          name: 'HYS',
          capabilities: ['jira'],
          roles: { jira: 'operator', compliance: null, organization: null }
        }
      ]
    else if (path.endsWith('/watcher/preferences/'))
      body = { outstanding_only: false, detail_fields: {} }
    await route.fulfill({ json: body })
  })
}

for (const theme of ['light', 'dark']) {
  for (const width of [320, 390, 1440]) {
    test(`PAT login preserves the connection card size and shows the verified account (${theme}, ${width})`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await shell(page, theme)
      const user = {
        username: 'operator',
        display_name: 'A Jira User With A Long Display Name For Responsive Layout'
      }
      let connected = false
      let postStarted = false
      let release!: () => void
      const pending = new Promise<void>((resolve) => (release = resolve))
      await page.route('**/api/integrations/jira/session/', async (route) => {
        if (route.request().method() === 'POST') {
          expect(route.request().postDataJSON()).toEqual({ personal_access_token: 'fixture-token' })
          postStarted = true
          await pending
          connected = true
        } else if (route.request().method() === 'DELETE') {
          connected = false
          return route.fulfill({ status: 204 })
        }
        await route.fulfill({
          json: {
            state: connected ? 'connected' : 'disconnected',
            user: connected ? user : null,
            expires_at: null
          }
        })
      })
      await page.goto('/app/integrations')
      const openJira = page.getByRole('button', { name: 'Open JIRA', exact: true })
      const disconnectJira = page.getByRole('button', { name: 'Disconnect from JIRA' })
      const connectJira = page.getByRole('button', { name: 'Connect to JIRA', exact: true })
      await expect(connectJira).toBeVisible()
      const card = page.locator('.integration-card')
      const status = card.getByRole('status')
      const disconnectedBounds = (await card.boundingBox())!
      const disconnectedStatusBounds = (await status.boundingBox())!
      await expect(openJira).toHaveCount(0)
      await expect(disconnectJira).toHaveCount(0)
      await card.screenshot({
        path: `test-results/jira-disconnected-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await connectJira.click()
      await expect(page.getByRole('dialog', { name: 'Connect to JIRA' })).toBeVisible()
      const sessionTab = page.getByRole('tab', { name: 'Session ID', exact: true })
      const patTab = page.getByRole('tab', { name: 'Personal Access Token', exact: true })
      await expect(sessionTab).toHaveAttribute('aria-selected', 'true')
      await sessionTab.focus()
      await sessionTab.press('ArrowRight')
      await expect(patTab).toBeFocused()
      await expect(patTab).toHaveAttribute('aria-selected', 'true')
      await patTab.press('ArrowLeft')
      await expect(sessionTab).toBeFocused()
      await page
        .getByLabel('Session ID', { exact: true })
        .and(page.locator('input'))
        .fill('discard-this-session')
      await patTab.click()
      const username = page.getByLabel('AW Center username')
      await expect(username).toHaveValue('operator')
      await expect(username).toHaveAttribute('readonly', '')
      const token = page
        .getByLabel('Personal Access Token', { exact: true })
        .and(page.locator('input'))
      await expect(token).toHaveAttribute('type', 'password')
      await token.fill('discard-this-token')
      await sessionTab.click()
      await expect(
        page.getByLabel('Session ID', { exact: true }).and(page.locator('input'))
      ).toHaveValue('')
      await patTab.click()
      await expect(token).toHaveValue('')
      const sessionBounds = await sessionTab.boundingBox()
      const patBounds = await patTab.boundingBox()
      expect(Math.abs(sessionBounds!.width - patBounds!.width)).toBeLessThan(2)
      await page.screenshot({
        path: `test-results/jira-login-${theme}-${width}.png`,
        fullPage: true,
        animations: 'disabled'
      })
      await token.fill('fixture-token')
      await token.press('Enter')
      await expect.poll(() => postStarted).toBe(true)
      await expect(sessionTab).toHaveAttribute('aria-disabled', 'true')
      await expect(page.getByRole('button', { name: 'Connect', exact: true })).toBeDisabled()
      await expect(openJira).toHaveCount(0)
      release()
      const account = page.getByText(`${user.display_name} (${user.username})`, {
        exact: true
      })
      await expect(account).toBeVisible()
      await expect(page.getByRole('status').filter({ hasText: 'Connected to JIRA' })).toContainText(
        `${user.display_name} (${user.username})`
      )
      const connectedBounds = (await card.boundingBox())!
      const connectedStatusBounds = (await status.boundingBox())!
      expect(connectedBounds.width).toBeCloseTo(disconnectedBounds.width, 0)
      expect(connectedBounds.height).toBeCloseTo(disconnectedBounds.height, 0)
      expect(connectedStatusBounds.width).toBeCloseTo(disconnectedStatusBounds.width, 0)
      expect(connectedStatusBounds.height).toBeCloseTo(disconnectedStatusBounds.height, 0)
      await expect(openJira).toBeEnabled()
      await expect(disconnectJira).toBeEnabled()
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true
      )
      await page.screenshot({
        path: `test-results/jira-connected-${theme}-${width}.png`,
        fullPage: true,
        animations: 'disabled'
      })
      await page.reload()
      await expect(account).toBeVisible()
      await openJira.click()
      await expect(page).toHaveURL(/\/app\/jira$/)
      await page.goto('/app/integrations')
      await disconnectJira.click()
      await expect(connectJira).toBeVisible()
      await expect(status).toContainText('Connection required')
      expect((await card.boundingBox())!.height).toBeCloseTo(disconnectedBounds.height, 0)
      await expect(openJira).toHaveCount(0)
      await expect(disconnectJira).toHaveCount(0)
      await connectJira.click()
      await expect(page.getByRole('button', { name: 'Connect', exact: true })).toBeVisible()
      await expect(patTab).toHaveAttribute('aria-selected', 'true')
      await expect(
        page.getByLabel('Personal Access Token', { exact: true }).and(page.locator('input'))
      ).toHaveValue('')
    })
  }
}

test('remembers the last connection tab across reloads and visits without retaining credentials', async ({
  page
}) => {
  await shell(page)
  await page.route('**/api/integrations/jira/session/', (route) =>
    route.fulfill({ json: { state: 'disconnected', user: null, expires_at: null } })
  )
  await page.goto('/app/integrations?connect=jira')
  const sessionTab = page.getByRole('tab', { name: 'Session ID', exact: true })
  const patTab = page.getByRole('tab', { name: 'Personal Access Token', exact: true })
  await expect(sessionTab).toHaveAttribute('aria-selected', 'true')
  await patTab.click()
  const token = page.getByLabel('Personal Access Token', { exact: true }).and(page.locator('input'))
  await token.fill('unsaved-token')
  await page.reload()
  await expect(patTab).toHaveAttribute('aria-selected', 'true')
  await expect(token).toHaveValue('')
  await page.goto('/app/')
  await page.goto('/app/integrations?connect=jira')
  await expect(patTab).toHaveAttribute('aria-selected', 'true')
  await patTab.press('Home')
  await expect(sessionTab).toHaveAttribute('aria-selected', 'true')
  const session = page.getByLabel('Session ID', { exact: true }).and(page.locator('input'))
  await session.fill('unsaved-session')
  await page.reload()
  await expect(sessionTab).toHaveAttribute('aria-selected', 'true')
  await expect(session).toHaveValue('')
  const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  expect(storage).not.toContain('unsaved-token')
  expect(storage).not.toContain('unsaved-session')
})

for (const theme of ['light', 'dark']) {
  for (const width of [320, 1440]) {
    test(`JIRA connection entry opens the dialog in place (${theme}, ${width})`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await shell(page, theme)
      await page.route('**/api/integrations/jira/session/', (route) =>
        route.fulfill({ json: { state: 'disconnected', user: null, expires_at: null } })
      )

      await page.goto('/app/jira?jira_tab=documents')
      const modal = page.getByRole('dialog', { name: 'Connect to JIRA' })
      await expect(modal).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(modal).toBeHidden()
      const entry = page.getByRole('region', { name: 'Connect to JIRA' })
      await expect(entry.getByRole('heading', { name: 'Connect to JIRA', level: 1 })).toBeVisible()
      await expect(entry).toContainText('Personal Access Token or Session ID')
      const connect = entry.getByRole('button', { name: 'Connect to JIRA' })
      await expect(connect).toBeInViewport({ ratio: 1 })
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true
      )
      await expect(page.getByRole('navigation', { name: 'Jira tools' })).toHaveCount(0)
      await expect(page.locator('.n-select[aria-label="Jira tool"]')).toHaveCount(0)
      await page.screenshot({
        path: `test-results/jira-connection-entry-${theme}-${width}.png`,
        animations: 'disabled'
      })
      await connect.focus()
      await expect(connect).toBeFocused()
      await connect.press('Enter')
      await expect(page.getByRole('dialog', { name: 'Connect to JIRA' })).toBeVisible()
    })
  }
}

test('Session ID login displays its real account and failed PAT attempts clear the field', async ({
  page
}) => {
  await shell(page)
  let connection = {
    state: 'disconnected',
    user: null as { username: string; display_name: string } | null,
    expires_at: null
  }
  await page.route('**/api/integrations/jira/session/', async (route) => {
    if (route.request().method() === 'POST') {
      const body = route.request().postDataJSON()
      if (body.personal_access_token)
        return route.fulfill({
          status: 400,
          json: {
            detail: 'Use a personal access token belonging to your AW Center username.',
            code: 'JIRA_ACCOUNT_MISMATCH'
          }
        })
      expect(body).toEqual({ JSESSIONID: 'fixture-session' })
      connection = {
        state: 'connected',
        user: { username: 'another-user', display_name: '' },
        expires_at: null
      }
    }
    await route.fulfill({ json: connection })
  })
  await page.goto('/app/jira?jira_tab=documents')
  await expect(page.getByText('Documents', { exact: true })).toHaveCount(0)
  await expect(page).toHaveURL(/\/app\/jira\?jira_tab=documents$/)
  await page.getByRole('tab', { name: 'Personal Access Token', exact: true }).click()
  await page
    .getByLabel('Personal Access Token', { exact: true })
    .and(page.locator('input'))
    .fill('wrong-account-token')
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(
    page.getByText('Use a personal access token belonging to your AW Center username.')
  ).toBeVisible()
  await expect(page.getByRole('dialog', { name: 'Connect to JIRA' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Open JIRA' })).toHaveCount(0)
  await expect(
    page.getByLabel('Personal Access Token', { exact: true }).and(page.locator('input'))
  ).toHaveValue('')
  await page.getByRole('tab', { name: 'Session ID', exact: true }).click()
  await page
    .getByLabel('Session ID', { exact: true })
    .and(page.locator('input'))
    .fill('fixture-session')
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(page).toHaveURL(/\/app\/jira\?jira_tab=documents$/)
  await expect(page.getByText('Generate document', { exact: true })).toBeVisible()
})

test('revalidates a saved token on entry and presents a replacement field after revocation', async ({
  page
}) => {
  await page.setViewportSize({ width: 390, height: 900 })
  await shell(page, 'dark')
  let revoked = false
  let restoreCount = 0
  await page.route('**/api/integrations/jira/session/', async (route) => {
    if (route.request().method() === 'PUT') {
      expect(route.request().postData()).toBeNull()
      restoreCount++
      if (revoked)
        return route.fulfill({
          status: 400,
          json: {
            code: 'JIRA_SAVED_TOKEN_INVALID',
            detail: 'Your saved JIRA token is no longer valid. Enter a new personal access token.'
          }
        })
    }
    return route.fulfill({
      json: {
        state: 'connected',
        user: { username: 'operator', display_name: '' },
        expires_at: null
      }
    })
  })
  await page.goto('/app/jira')
  await expect(page.getByText('Watcher', { exact: true })).toBeVisible()
  revoked = true
  await page.reload()
  await expect(
    page.getByRole('dialog').getByRole('alert').filter({ hasText: 'saved JIRA token' })
  ).toBeVisible()
  await expect(page.getByText('Watcher', { exact: true })).toHaveCount(0)
  await page.screenshot({
    path: 'test-results/jira-connection-entry-warning-dark-390.png',
    animations: 'disabled'
  })
  await expect(
    page.getByLabel('Personal Access Token', { exact: true }).and(page.locator('input'))
  ).toHaveValue('')
  await expect(page.getByRole('button', { name: 'Connect', exact: true })).toBeDisabled()
  await expect(page.getByRole('dialog', { name: 'Connect to JIRA' })).toBeVisible()
  expect(restoreCount).toBe(2)
})

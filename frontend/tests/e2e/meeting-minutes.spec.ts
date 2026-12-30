import { expect, test } from '@playwright/test'

for (const [theme, width] of [
  ['light', 390],
  ['light', 1440],
  ['dark', 1440],
  ['dark', 390]
] as const) {
  test(`meeting actions can be reviewed and published in ${theme} at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.emulateMedia({ colorScheme: theme })
    const pageErrors: string[] = []
    page.on('pageerror', (err) => pageErrors.push(err.message))
    const job = {
      id: 'source',
      kind: 'jira.read_meeting_minutes',
      status: 'succeeded',
      input_name: 'minutes.docx',
      result_summary: { project: 'hys' },
      jira_draft: { id: 'draft', status: 'published' }
    }
    const draft = {
      id: 'draft',
      source_job: 'source',
      summary: 'Meeting review',
      description: 'Decisions',
      status: 'published',
      project_key: 'CHN',
      jira_issue_key: 'CHN-42',
      version: 4,
      events: [],
      project_slugs: ['hys'],
      allowed_actions: {},
      extra_fields: {}
    }
    const responses: Record<string, unknown> = {
      'session/': {
        state: 'authenticated',
        user: {
          id: 7,
          username: 'operator',
          permissions: [
            { codename: 'use_jira_minutes', content_type: { app_label: 'integrations' } }
          ],
          is_superuser: false
        }
      },
      'users/preferences/': { theme: 'system' },
      'projects/': [
        {
          slug: 'hys',
          name: 'HYS',
          capabilities: ['jira'],
          roles: { jira: 'publisher', organization: null, compliance: null }
        }
      ],
      'integrations/jira/session/': { state: 'connected', expires_at: '2027-01-01T00:00:00Z' },
      'integrations/jira/projects/': [{ slug: 'hys', name: 'HYS' }],
      'integrations/jira/meeting-minutes/jobs/': job,
      'integrations/jira/issue-drafts/draft/': draft
    }
    let finishUpload!: () => void
    const uploadPending = new Promise<void>((resolve) => {
      finishUpload = resolve
    })
    let published: unknown
    await page.route('**/api/**', async (route) => {
      if (route.request().url().endsWith('/jira/projects/?availability=1'))
        return route.fulfill({ json: { jira: true, office: true } })
      const path = new URL(route.request().url()).pathname.slice('/api/'.length)
      if (path === 'integrations/jira/meeting-minutes/jobs/') {
        expect(route.request().postData()).toContain('name="project_slugs"')
        expect(route.request().postData()).toContain('hys')
        await uploadPending
      }
      if (path.startsWith('releases/')) return route.fulfill({ status: 204 })
      if (path === 'integrations/jira/meeting-minutes/draft/actions/') {
        if (route.request().method() === 'POST') {
          published = route.request().postDataJSON()
          return route.fulfill({ json: { id: 'batch' } })
        }
        return route.fulfill({
          json: {
            actions: [
              {
                no: '1',
                action_item: 'Review checklist',
                responsible: 'Team',
                assignee: 'team-a',
                due_date: '20.11.2026'
              },
              { no: '2', action_item: 'Excluded', responsible: '', due_date: '' }
            ],
            fields: [{ id: 'customfield_82003', name: 'Reviewer', schema: { type: 'user' } }]
          }
        })
      }
      return route.fulfill({ json: responses[path] ?? {} })
    })
    await page.goto('/app/jira?jira_tab=minutes')
    await expect(page.getByRole('button', { name: 'Choose Word document' })).toBeVisible()
    const chooser = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: 'Choose Word document' }).press('Enter')
    await (
      await chooser
    ).setFiles({
      name: 'minutes.docx',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from('upload-fixture')
    })
    await expect(
      page.getByRole('button', { name: 'Analyse minutes and prepare drafts' })
    ).toHaveCount(0)
    await expect(page.getByText('Uploading minutes.docx', { exact: true })).toBeVisible()
    finishUpload()
    await expect(page.getByRole('link', { name: 'Open in Job Center' })).toHaveAttribute(
      'href',
      /job=source$/
    )
    expect(published).toBeUndefined()
    const review = page.getByRole('region', { name: 'Meeting actions' })
    const include = review.getByRole('checkbox', { name: 'Include action 2' })
    await include.press('Space')
    await expect(review.getByText('Excluded', { exact: true })).toBeVisible()
    await expect(review.getByRole('status')).toHaveText('1 of 2 selected')
    const summary = review.getByRole('textbox', { name: 'Summary' })
    const assignee = review.getByRole('textbox', { name: /Assignee username/ })
    await expect(assignee).toHaveValue('team-a')
    await assignee.fill('jira-user')
    await review.getByRole('textbox', { name: 'Reviewer' }).fill('reviewer-a')
    const submit = review.getByRole('button', { name: 'Create selected subtasks' })
    await summary.fill(' ')
    await expect(submit).toBeDisabled()
    await expect(review.getByText('Enter a summary to create this subtask.')).toBeVisible()
    await summary.fill('Review checklist')
    await include.press('Space')
    await expect(review.getByRole('textbox', { name: 'Summary' }).nth(1)).toHaveValue('Excluded')
    await include.press('Space')
    await page.getByText('Published task details', { exact: true }).click()
    await expect(page.getByText('Decisions', { exact: true })).toBeVisible()
    await page.getByText('Published task details', { exact: true }).click()
    await include.scrollIntoViewIfNeeded()
    await page.screenshot({
      path: test.info().outputPath('meeting-review.png'),
      animations: 'disabled'
    })
    await submit.click()
    await page.getByRole('button', { name: 'Confirm', exact: true }).click()
    await expect(page.getByRole('link', { name: 'Open subtask job' })).toHaveAttribute(
      'href',
      /job=batch/
    )
    expect(published).toMatchObject({
      items: [
        {
          summary: 'Review checklist',
          due_date: '2026-11-20',
          assignee: 'jira-user',
          fields: { customfield_82003: 'reviewer-a' }
        }
      ]
    })
    expect(pageErrors).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width
    )
  })
}

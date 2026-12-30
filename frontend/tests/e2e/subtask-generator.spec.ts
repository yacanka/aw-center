import { expect, test, type Page, type Route } from '@playwright/test'
import type { IJiraField, ISubtaskListItem } from '../../src/features/integrations/jira/models/jira'

const fields = [
  { id: 'description', name: 'Description', schema: { type: 'string' } },
  { id: 'duedate', name: 'Due Date', schema: { type: 'date' } },
  {
    id: 'priority',
    name: 'Priority',
    schema: { type: 'priority' },
    allowedValues: [
      { value: 'High', label: 'High' },
      { value: 'Low', label: 'Low' }
    ]
  }
]

test('fields remain editable after a delayed saved-list response and automatic field lookup', async ({
  page
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  let releaseContent!: () => void
  const contentReady = new Promise<void>((resolve) => {
    releaseContent = resolve
  })
  await jiraShell(page, contentReady)
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Loading saved lists')
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  releaseContent()
  await expect(page.getByText('Review checklist', { exact: true })).toBeVisible()
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Due Date$/ })
    .click()
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await expect(page.getByPlaceholder('Due Date')).toHaveCount(3)
  expect(errors).toEqual([])
})

test('only a valid parent URL triggers one automatic field request', async ({ page }) => {
  await jiraShell(page)
  let calls = 0
  page.on('request', (request) => {
    if (request.url().endsWith('/subtasks/fields/')) calls++
  })
  await page.goto('/app/jira?jira_tab=subtask')
  const parent = page.getByRole('textbox', { name: 'Parent issue URL' })
  await expect(page.getByRole('button', { name: 'Load Fields' })).toHaveCount(0)
  await parent.fill('CHN-42')
  await expect(
    page.getByRole('status').filter({ hasText: 'Enter a full JIRA issue URL' })
  ).toBeVisible()
  expect(calls).toBe(0)
  await parent.fill('https://jira.test/browse/CHN-4')
  await expect(page.getByRole('button', { name: 'Look up parent' })).toBeVisible()
  expect(calls).toBe(0)
  await parent.evaluate((field: HTMLInputElement) => {
    field.value = 'https://jira.test/browse/CHN-42?view=all#history'
    field.dispatchEvent(new InputEvent('input', { inputType: 'insertFromPaste', bubbles: true }))
  })
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  expect(calls).toBe(1)
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`generator actions and field selection fit ${theme} mode at ${width}px`, async ({
      page
    }) => {
      const errors: string[] = []
      page.on('pageerror', (error) => errors.push(error.message))
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await jiraShell(page)
      await page.goto('/app/jira?jira_tab=subtask')
      await expect(page.getByText('JIRA Subtask Generator', { exact: true })).toBeVisible()
      await page
        .getByRole('textbox', { name: 'Parent issue URL' })
        .fill('https://jira.test/browse/CHN-42')
      await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
      const actions = page.locator('.subtask-generator-actions')
      await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
      await page.locator('.subtask-tools > .n-select').click()
      await page
        .locator('.n-base-select-option:visible')
        .filter({ hasText: /^Priority$/ })
        .click()
      await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
      await expect(page.locator('.n-base-select-option:visible')).toHaveCount(0)
      await expect(page.locator('.subtask-bulk-fields > *')).toHaveCount(3)
      const rowSummary = await page.locator('.n-dynamic-input-item .n-input').first().boundingBox()
      expect(rowSummary!.width).toBeGreaterThanOrEqual(160)
      await chooseList(page, 'Release checklist')
      await expect(page.getByPlaceholder('Summary').nth(1)).toHaveValue('Release')
      await chooseList(page, 'Review checklist')
      await expect(page.getByPlaceholder('Summary').nth(1)).toHaveValue('Review one')
      const generate = await actions
        .getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ })
        .boundingBox()
      expect(generate).not.toBeNull()
      expect(generate!.x + generate!.width).toBeLessThanOrEqual(width)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width
      )
      expect(errors).toEqual([])
      await page.screenshot({
        animations: 'disabled',
        path: test.info().outputPath(`list-generator-${theme}-${width}.png`),
        fullPage: true
      })
    })
  }
}

for (const listKind of ['saved', 'new'] as const) {
  test(`first dynamic field can be added to a ${listKind} list without render errors`, async ({
    page
  }) => {
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    const state = await jiraShell(page)
    state.content.lists[0].fields = []
    state.content.lists[0].list = [{ summary: 'Review', fields: {} }]
    await page.goto('/app/jira')
    await page.getByText('Subtasks', { exact: true }).click()
    await expect(page.getByPlaceholder('Summary')).toHaveCount(2)
    if (listKind === 'new') {
      await listAction(page, 'New list')
      await page.getByRole('button', { name: 'Add subtask row', exact: true }).click()
      await page.getByPlaceholder('Summary').nth(1).fill('New review')
    }
    await page
      .getByRole('textbox', { name: 'Parent issue URL' })
      .fill('https://jira.test/browse/CHN-42')
    await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
    await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
    await page.locator('.subtask-tools > .n-select').click()
    await page
      .locator('.n-base-select-option:visible')
      .filter({ hasText: /^Description$/ })
      .click()
    await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
    await expect(page.getByPlaceholder('Description')).toHaveCount(2)
    await page.getByPlaceholder('Description').nth(1).fill('Dynamic details')
    await saveLists(page)
    await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
    const saved = state.content.lists[listKind === 'new' ? 2 : 0]
    expect(saved.fields?.map((field) => field.id)).toEqual(['description'])
    expect(saved.list[0].fields?.description).toBe('Dynamic details')
    expect(errors).toEqual([])
  })
}

test('dynamic columns can be selected, cleared and selected again across list tabs', async ({
  page
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const state = await jiraShell(page)
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  for (const title of ['Review checklist', 'Release checklist', 'Review checklist']) {
    await chooseList(page, title)
    const picker = page.locator('.subtask-tools > .n-select')
    const list = state.content.lists.find((list) => list.title === title)!
    const selected = new Set(list.fields?.map((field) => field.id))
    for (const name of [
      'Due Date',
      'Priority',
      'Description',
      'Description',
      'Priority',
      'Due Date',
      'Description'
    ]) {
      await picker.click()
      await page
        .locator('.n-base-select-option:visible')
        .filter({ hasText: new RegExp(`^${name}$`) })
        .click()
      await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
      const id = fields.find((field) => field.name === name)!.id
      if (selected.has(id)) selected.delete(id)
      else selected.add(id)
      await expect(page.locator('.subtask-bulk-fields > *')).toHaveCount(selected.size + 1)
      expect(errors).toEqual([])
    }
    let releaseSave!: () => void
    state.saveReady = new Promise<void>((resolve) => {
      releaseSave = resolve
    })
    const savedVersion = state.content.version
    const savedResponse = page.waitForResponse(
      (response) =>
        response.request().method() === 'PUT' &&
        new URL(response.url()).pathname === '/api/integrations/jira/subtasks/saved-lists/'
    )
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
    expect(state.content.version).toBe(savedVersion)
    releaseSave()
    expect((await savedResponse).status()).toBe(200)
    expect(
      state.content.lists
        .find((list) => list.title === title)!
        .fields?.map((field) => field.id)
        .sort()
    ).toEqual([...selected].sort())
  }
})

test('a bulk update skips a column removed from the current list', async ({ page }) => {
  const state = await jiraShell(page)
  await page.goto('/app/jira?jira_tab=subtask')
  await page.getByText('Bulk edit', { exact: true }).click()
  const bulk = page.locator('.subtask-bulk-fields')
  await bulk.getByPlaceholder('Description').fill('Hidden change')
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Description$/ })
    .click()
  await bulk.getByPlaceholder('Summary').click()
  await expect(page.getByRole('button', { name: 'Apply to 2 rows' })).toBeDisabled()
  await bulk.getByPlaceholder('Summary').fill('Reviewed')
  await page.getByRole('button', { name: 'Apply to 2 rows' }).click()
  await saveLists(page)
  expect(state.content.lists[0].list.map((row) => [row.summary, row.fields?.description])).toEqual([
    ['Reviewed', 'Details one'],
    ['Reviewed', 'Details two']
  ])
  expect(state.content.lists[1].list[0].summary).toBe('Release')
})

test('custom field values survive bulk editing, Save, reload and Generate', async ({ page }) => {
  const metadata: IJiraField[] = [
    { id: 'customfield_10001', name: 'Acceptance criteria', schema: { type: 'string' } },
    { id: 'customfield_10002', name: 'Estimate', schema: { type: 'number' } },
    { id: 'customfield_10003', name: 'Verified', schema: { type: 'boolean' } },
    {
      id: 'customfield_10004',
      name: 'Category',
      schema: { type: 'option' },
      allowedValues: [{ id: '12', value: 'Review', label: 'Review' }]
    }
  ]
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const state = await jiraShell(page, Promise.resolve(), metadata)
  state.content.lists[0].fields = []
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  for (const field of metadata) {
    await page.locator('.subtask-tools > .n-select').click()
    await page
      .locator('.n-base-select-option:visible')
      .filter({ hasText: new RegExp(`^${field.name}$`) })
      .click()
    await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
    await expect(page.locator('.n-base-select-option:visible')).toHaveCount(0)
  }
  await page.getByText('Bulk edit', { exact: true }).click()
  const bulk = page.locator('.subtask-bulk-fields')
  await bulk.getByPlaceholder('Acceptance criteria').fill('Approved criteria')
  await bulk.getByPlaceholder('Estimate').fill('0')
  await bulk.locator('.n-select').nth(0).click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^False$/ })
    .click()
  await bulk.locator('.n-select').nth(1).click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Review$/ })
    .click()
  await page.getByRole('button', { name: 'Apply to 2 rows', exact: true }).click()
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  const expected = {
    description: 'Details one',
    customfield_10001: 'Approved criteria',
    customfield_10002: 0,
    customfield_10003: false,
    customfield_10004: '12'
  }
  expect(state.content.lists[0].list[0].fields).toEqual(expected)
  await page.reload()
  await page.getByText('Subtasks', { exact: true }).click()
  await expect(page.getByPlaceholder('Acceptance criteria').nth(1)).toHaveValue('Approved criteria')
  await expect(page.getByPlaceholder('Estimate').nth(1)).toHaveValue('0')
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ }).click()
  await expect
    .poll(() => state.created)
    .toMatchObject({
      issue: 'CHN-42',
      items: [
        {
          summary: 'Review one',
          description: 'Details one',
          fields: {
            customfield_10001: 'Approved criteria',
            customfield_10002: 0,
            customfield_10003: false,
            customfield_10004: '12'
          }
        },
        {
          summary: 'Review two',
          description: 'Details two',
          fields: {
            customfield_10001: 'Approved criteria',
            customfield_10002: 0,
            customfield_10003: false,
            customfield_10004: '12'
          }
        }
      ]
    })
  expect(errors).toEqual([])
})

test('live metadata can replace a saved editor type before adding another column', async ({
  page
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const metadata: IJiraField[] = [
    {
      id: 'customfield_10001',
      name: 'Category',
      schema: { type: 'option-with-child', custom: 'jira:cascadingselect' },
      allowedValues: [
        {
          id: '12',
          value: 'Parent',
          label: 'Parent',
          children: [{ id: '13', value: 'Child', label: 'Child' }]
        }
      ]
    },
    { id: 'customfield_10002', name: 'Notes', schema: { type: 'string' } }
  ]
  const state = await jiraShell(page, Promise.resolve(), metadata)
  state.content.lists[0].fields = [
    { id: 'customfield_10001', name: 'Category', schema: { type: 'string' } }
  ]
  state.content.lists[0].list = [{ summary: 'Review', fields: { customfield_10001: '12' } }]
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await expect(page.getByPlaceholder('Category')).toHaveCount(2)
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  await expect(page.getByText('Child option', { exact: true })).toHaveCount(1)
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Notes$/ })
    .click()
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await expect(page.getByPlaceholder('Notes')).toHaveCount(2)
  await page.getByPlaceholder('Notes').nth(1).fill('Updated notes')
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(state.content.lists[0].list[0].fields?.customfield_10002).toBe('Updated notes')
  expect(errors).toEqual([])
})

test('dynamic fields can change while a saved-content error is visible', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const state = await jiraShell(page)
  state.failSave = true
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page.getByPlaceholder('Summary').nth(1).fill('Unsaved review')
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await saveLists(page)
  await expect(page.getByRole('alert')).toContainText('Saved lists could not be saved.')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Due Date$/ })
    .click()
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await expect(page.getByPlaceholder('Due Date')).toHaveCount(3)
  state.failSave = false
  await saveLists(page)
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(state.content.lists[0].fields?.map((field) => field.id)).toEqual([
    'description',
    'duedate'
  ])
  expect(errors).toEqual([])
})

test('duplicate saved field definitions do not prevent adding live fields', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const state = await jiraShell(page)
  state.content.lists[0].fields = [fields[0], fields[0]]
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Priority$/ })
    .click()
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await page.getByText('Bulk edit', { exact: true }).click()
  await expect(
    page.locator('.subtask-bulk-fields').getByText('Priority', { exact: true })
  ).toBeVisible()
  expect(errors).toEqual([])
})

test('original named lists retain rename, bulk values, dynamic columns, Save and Generate', async ({
  page
}) => {
  const state = await jiraShell(page)
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await expect(page.getByText('JIRA Subtask Generator', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  await expect(page.getByPlaceholder('Summary')).toHaveCount(3)

  await listAction(page, 'Rename list')
  const title = page.getByRole('textbox', { name: 'List name' })
  await title.fill('Renamed checklist')
  await title.press('Enter')
  await page.getByText('Bulk edit', { exact: true }).click()
  await expect(page.getByRole('button', { name: 'Apply to 2 rows' })).toBeDisabled()
  await page.getByPlaceholder('Summary').first().fill('Batch review')
  await page.getByPlaceholder('Description').first().fill('Bulk details')
  await page.getByRole('button', { name: 'Apply to 2 rows' }).click()
  await expect(page.getByPlaceholder('Summary').nth(1)).toHaveValue('Batch review')
  await expect(page.getByPlaceholder('Summary').nth(2)).toHaveValue('Batch review')
  await expect(page.getByPlaceholder('Description').nth(2)).toHaveValue('Bulk details')

  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  await page.locator('.subtask-tools > .n-select').click()
  await page
    .locator('.n-base-select-option:visible')
    .filter({ hasText: /^Priority$/ })
    .click()
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await expect(
    page.locator('.subtask-bulk-fields').getByText('Priority', { exact: true })
  ).toBeVisible()

  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(state.content.lists[0].title).toBe('Renamed checklist')
  expect(state.content.lists[0].fields?.map((field) => field.id)).toEqual([
    'description',
    'priority'
  ])
  expect(state.content.lists[1].list[0].summary).toBe('Release')

  await page.reload()
  await page.getByText('Subtasks', { exact: true }).click()
  await expect(page.getByText('Renamed checklist', { exact: true })).toBeVisible()
  await expect(page.getByPlaceholder('Description').nth(1)).toHaveValue('Bulk details')
  await page.screenshot({ path: test.info().outputPath('list-generator.png'), fullPage: true })
  await chooseList(page, 'Release checklist')
  await expect(page.getByPlaceholder('Summary').nth(1)).toHaveValue('Release')
  await chooseList(page, 'Renamed checklist')
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ }).click()
  await expect
    .poll(() => state.created)
    .toEqual({
      issue: 'CHN-42',
      items: [
        {
          summary: 'Batch review',
          description: 'Bulk details',
          assignee: '',
          due_date: null,
          fields: {}
        },
        {
          summary: 'Batch review',
          description: 'Bulk details',
          assignee: '',
          due_date: null,
          fields: {}
        }
      ]
    })
  await expect(page.getByText('Subtasks created successfully.', { exact: true })).toBeVisible()
  await expect(page.locator('.subtask-progress .n-progress')).toBeVisible()
  await expect(
    page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ })
  ).toHaveCount(1)
})

test('failed content saves retain unsaved edits and can be retried', async ({ page }) => {
  const state = await jiraShell(page)
  state.failSave = true
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page.getByPlaceholder('Summary').nth(1).fill('Unsaved review')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).click()
  await saveLists(page)
  await expect(page.getByRole('alert')).toContainText('Saved lists could not be saved.')
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeEnabled()
  expect(state.content.lists[0].list[0].summary).toBe('Review one')
  state.failSave = false
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(state.content.lists[0].list[0].summary).toBe('Unsaved review')
})

test('saved list tabs and subtask rows can be added and removed without changing other lists', async ({
  page
}) => {
  const state = await jiraShell(page)
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await listAction(page, 'New list')
  await expect(page.getByText('New List', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Add subtask row', exact: true }).click()
  await page.getByPlaceholder('Summary').nth(1).fill('New review')
  await page.locator('.n-dynamic-input-item__action').first().getByRole('button').last().click()
  await expect(page.getByPlaceholder('Summary')).toHaveCount(3)
  await page.getByPlaceholder('Summary').nth(2).fill('Second review')
  await page.locator('.n-dynamic-input-item__action').first().getByRole('button').first().click()
  await expect(page.getByPlaceholder('Summary')).toHaveCount(2)
  await expect(page.getByPlaceholder('Summary').nth(1)).toHaveValue('Second review')
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(state.content.lists).toHaveLength(3)
  expect(state.content.lists[2].list).toEqual([{ summary: 'Second review', fields: {} }])
  await listAction(page, 'Remove list')
  await expect(page.getByText('New List', { exact: true })).toHaveCount(0)
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(state.content.lists.map((list) => list.title)).toEqual([
    'Review checklist',
    'Release checklist'
  ])
})

test('unsaved subtask lists guard Excel, app navigation and browser unload until saved', async ({
  page
}) => {
  await jiraShell(page)
  await page.goto('/app/jira?jira_tab=subtask')
  const row = page.locator('.n-dynamic-input-item').first().getByPlaceholder('Summary')
  await row.fill('Retain this change')
  const unloadBlocked = () =>
    page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true })))
  expect(await unloadBlocked()).toBe(true)
  const excel = page.getByText('Excel', { exact: true })
  const hub = page.getByRole('button', { name: 'Connected' })
  for (const target of [excel, hub]) {
    const handled = page.waitForEvent('dialog').then(async (dialog) => {
      const message = dialog.message()
      await dialog.dismiss()
      expect(message).toContain('unsaved subtask list')
    })
    await Promise.all([handled, target.click()])
    await expect(row).toHaveValue('Retain this change')
    await expect(page).toHaveURL(/jira_tab=subtask/)
  }
  await saveLists(page)
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  expect(await unloadBlocked()).toBe(false)
  await excel.click()
  await expect(page).toHaveURL(/jira_tab=excelSubtask/)
  await page.getByText('List', { exact: true }).click()
  await expect(row).toHaveValue('Retain this change')
  await row.fill('Discard me')
  page.once('dialog', (dialog) => dialog.accept())
  await hub.click()
  await expect(page).toHaveURL(/app\/integrations/)
})

test('saved lists can be renamed from a keyboard-accessible action', async ({ page }) => {
  await jiraShell(page)
  await page.goto('/app/jira?jira_tab=subtask')
  const rename = page.getByRole('button', { name: 'List actions', exact: true })
  await rename.focus()
  await rename.press('Enter')
  await expect(page.getByRole('menuitem', { name: 'Rename list' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  const title = page.getByRole('textbox', { name: 'List name', exact: true })
  await expect(title).toBeFocused()
  await title.fill('Updated checklist')
  await title.press('Enter')
  await expect(page.getByText('Updated checklist', { exact: true })).toBeVisible()
  await expect(rename).toBeFocused()
  await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeEnabled()
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [320, 1440]) {
    test(`Excel generator keeps its parent field and actions usable in ${theme} at ${width}px`, async ({
      page
    }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ colorScheme: theme })
      await jiraShell(page)
      await page.goto('/app/jira?jira_tab=excelSubtask')
      await page.waitForLoadState('networkidle')
      await expect(page.getByRole('button', { name: 'Load Fields' })).toHaveCount(0)
      const generate = page.getByRole('button', {
        name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/
      })
      const generateBox = (await generate.boundingBox())!
      expect(generateBox.x + generateBox.width).toBeLessThanOrEqual(width)
      const parent = page.getByRole('textbox', { name: 'Parent issue URL' })
      const parentBox = (await parent.boundingBox())!
      expect(parentBox.width).toBeGreaterThan(generateBox.width)
      if (width === 320) {
        expect(parentBox.y + parentBox.height).toBeLessThanOrEqual(generateBox.y)
        await expect(page.getByRole('radio', { name: 'Excel' })).toBeInViewport()
      }
      await parent.fill('https://jira.test/browse/CHN-42')
      await parent.press('Enter')
      await expect(
        page.getByRole('status').filter({ hasText: '4 subtask fields loaded' })
      ).toBeVisible()
      await page.screenshot({ path: test.info().outputPath(`excel-${theme}-${width}.png`) })
    })
  }
}

test('Excel inspects on selection, prefills exact fields and leaves suggestions editable', async ({
  page
}) => {
  const state = await jiraShell(page)
  let inspections = 0
  await page.route('**/api/integrations/jira/subtasks/workbook/', (route) => {
    expect(route.request().postData()).toContain('CHN-42')
    inspections++
    return json(route, { columns: ['Summary', 'Description', 'Sorumlu', 'Target Date'] })
  })
  await page.goto('/app/jira?jira_tab=excelSubtask')
  await expect(page.locator('.excel-upload')).toHaveCount(0)
  const parent = page.getByRole('textbox', { name: 'Parent issue URL' })
  await parent.fill('https://jira.test/browse/CHN-42')
  await parent.press('Enter')
  await page.locator('input[type=file]').setInputFiles({
    name: 'tasks.xlsx',
    mimeType: 'application/octet-stream',
    buffer: Buffer.from('mocked-workbook')
  })
  await expect(page.getByRole('button', { name: 'Analyse workbook' })).toHaveCount(0)
  await expect(page.getByText('2 matched automatically · 2 unmapped')).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'JIRA field for Summary' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Use Assignee' }).click()
  await expect(page.getByRole('button', { name: 'Use Due Date' })).toBeVisible()
  await page.getByRole('button', { name: 'Show all mappings' }).click()
  await expect(page.getByRole('textbox', { name: 'JIRA field for Summary' })).toBeVisible()
  expect(state.workbookBody).toBe('')
  await page.getByRole('button', { name: 'Create subtasks for CHN-42' }).click()
  await expect.poll(() => state.workbookBody).toContain('"column":"Summary","field":"summary"')
  expect(state.workbookBody).toContain('"column":"Description","field":"description"')
  expect(state.workbookBody).toContain('"column":"Sorumlu","field":"assignee"')
  expect(state.workbookBody).not.toContain('"field":"duedate"')
  expect(inspections).toBe(1)
})

test('original Excel tab keeps the four field mappings and clears them on file removal', async ({
  page
}) => {
  const state = await jiraShell(page)
  await page.goto('/app/jira')
  await page.getByText('Subtasks', { exact: true }).click()
  await page.getByText('Excel', { exact: true }).click()
  await expect(page.getByText('JIRA Subtask Generator from Excel', { exact: true })).toBeVisible()
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  await expect(page.getByText('CHN-42: 4 subtask fields loaded.', { exact: false })).toBeVisible()
  const upload = {
    name: 'subtasks.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('mocked-workbook')
  }
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Choose an Excel workbook' }).press('Enter')
  await (await chooser).setFiles(upload)
  await expect(page.getByText('Excel Column Names', { exact: true })).toBeVisible()
  await expect(page.getByText('JIRA Field Names', { exact: true })).toBeVisible()
  const mappings = page.locator('.n-select')
  await expect(mappings).toHaveCount(4)
  await expect(page.getByRole('textbox', { name: 'JIRA field for Title' })).toBeVisible()
  for (const [index, name] of ['Summary', 'Description', 'Assignee', 'Due Date'].entries()) {
    await mappings.nth(index).click()
    if (index === 1) {
      await expect(
        page.locator('.n-base-select-option:visible').filter({ hasText: /^Summary \*$/ })
      ).toHaveClass(/n-base-select-option--disabled/)
    }
    await page
      .locator('.n-base-select-option:visible')
      .filter({ hasText: new RegExp(`^${name}( \\*)?$`) })
      .click()
    await expect(page.locator('.n-base-select-option:visible')).toHaveCount(0)
  }
  await page.screenshot({ path: test.info().outputPath('excel-generator.png'), fullPage: true })
  await page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ }).click()
  await expect.poll(() => state.workbookBody).toContain('"column":"Title","field":"summary"')
  expect(state.workbookBody).toContain('"column":"Details","field":"description"')
  expect(state.workbookBody).toContain('"column":"Owner","field":"assignee"')
  expect(state.workbookBody).toContain('"column":"Due","field":"duedate"')
  expect(state.workbookBody).not.toMatch(/JSESSIONID|credential/)
  await expect(page.getByText('Subtasks created successfully.', { exact: true })).toBeVisible()
  await page.locator('.n-upload-file-info__action button').click()
  await expect(mappings).toHaveCount(0)
  await page.locator('input[type="file"]').setInputFiles(upload)
  await expect(mappings).toHaveCount(4)
  await mappings.first().click()
  await expect(
    page.locator('.n-base-select-option:visible').filter({ hasText: /^Summary \*$/ })
  ).not.toHaveAttribute('aria-disabled', 'true')
  await expect(page.locator('.n-base-select-option:visible')).toHaveCount(4)
})

for (const [theme, width] of [
  ['light', 1440],
  ['dark', 320]
] as const) {
  test(`DCC warnings can be acknowledged and confirmed in ${theme} at ${width}px`, async ({
    page
  }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.emulateMedia({ colorScheme: theme })
    await jiraShell(page)
    const preview = {
      id: 'dcc-job',
      title: 'DCC document',
      status: 'awaiting_confirmation',
      confirmation_expires_at: '2027-01-01T00:00:00Z',
      result_summary: {
        issue_key: 'DCC-123',
        project: 'Flight systems',
        output_name: `${'LongDccFileName'.repeat(12)}.docx`,
        readiness_warning_codes: ['needs-review'],
        requires_readiness_acknowledgement: true,
        readiness_checks: [
          {
            code: 'needs-review',
            status: 'warning',
            title: 'Review source',
            detail: 'One field needs review.',
            recovery_hint: 'Check the source.'
          }
        ]
      }
    }
    await page.route('**/api/integrations/jira/jobs/create-document/preview/', (route) => {
      expect(route.request().postDataJSON()).toEqual({ url: 'DCC-123' })
      return json(route, preview)
    })
    await page.route('**/api/integrations/jira/jobs/create-document/dcc-job/confirm/', (route) => {
      expect(route.request().postDataJSON()).toEqual({
        acknowledged_warning_codes: ['needs-review']
      })
      return json(route, {
        ...preview,
        status: 'succeeded',
        progress: 100,
        message: '',
        output_name: 'DCC-123.docx',
        download_url: '/api/jobs/dcc-job/download/'
      })
    })
    await page.route('**/api/jobs/dcc-job/download/', (route) =>
      route.fulfill({ body: 'fixture', contentType: 'application/octet-stream' })
    )
    await page.goto('/app/jira?jira_tab=jira')
    await page.getByRole('textbox', { name: 'JIRA task URL or issue key' }).fill('DCC-123')
    await page.getByRole('button', { name: 'Review document preview' }).click()
    await expect(
      page.getByText('One field needs review. Check the source.', { exact: true })
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'Next step' })).toHaveCount(0)
    const confirm = page.getByRole('button', {
      name: 'Confirm, generate and download',
      exact: true
    })
    await expect(confirm).toBeDisabled()
    const acknowledgement = page.getByRole('checkbox', {
      name: /I reviewed every readiness warning/
    })
    await acknowledgement.focus()
    await acknowledgement.press('Space')
    await expect(acknowledgement).toBeChecked()
    await expect(confirm).toBeInViewport()
    const confirmationBox = (await confirm.boundingBox())!
    expect(confirmationBox.x + confirmationBox.width).toBeLessThanOrEqual(width)
    await page.screenshot({
      path: test.info().outputPath(`dcc-${theme}-${width}.png`),
      fullPage: true
    })
    const result = page.waitForEvent('download')
    await confirm.click()
    expect((await result).suggestedFilename()).toBe('DCC-123.docx')
    await expect(page.getByRole('button', { name: 'Download DOCX' })).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: /^Completed$/ })).toBeVisible()
    await expect(page.getByText('Waiting for a worker.')).toHaveCount(0)
  })
}

for (const language of ['en', 'tr']) {
  test(`DCC refreshes an expired preview without carrying over prior approval (${language})`, async ({
    page
  }) => {
    const tr = language === 'tr'
    await jiraShell(page)
    await page.route('**/api/users/preferences/', (route) =>
      json(route, { theme: tr ? 'dark' : 'light', language })
    )
    const preview = {
      id: 'dcc-original',
      title: 'DCC document',
      status: 'awaiting_confirmation',
      result_summary: {
        issue_key: 'DCC-123',
        readiness_checks: [
          {
            code: 'DCC_PANEL_COVERAGE',
            status: 'warning',
            title: 'Panel coverage',
            detail: 'No panel subtasks are captured.',
            recovery_hint: 'Check the source.'
          }
        ],
        readiness_warning_codes: ['DCC_PANEL_COVERAGE'],
        requires_readiness_acknowledgement: true
      }
    }
    await page.route('**/api/jobs/dcc-original/', (route) => json(route, preview))
    let confirmations = 0
    await page.route('**/api/integrations/jira/jobs/create-document/*/confirm/', (route) => {
      confirmations++
      expect(route.request().postDataJSON()).toEqual({
        acknowledged_warning_codes: ['DCC_PANEL_COVERAGE']
      })
      return json(route, { detail: 'The DCC preview expired.', code: 'DCC_PREVIEW_EXPIRED' }, 410)
    })
    let previews = 0
    await page.route('**/api/integrations/jira/jobs/create-document/preview/', (route) => {
      previews++
      expect(route.request().postDataJSON()).toEqual({ url: 'DCC-123' })
      return json(route, { ...preview, id: 'dcc-refreshed' })
    })
    await page.goto('/app/jira?jira_tab=jira&dcc_job=dcc-original')
    await expect(
      page.getByText(tr ? /Panel alt görevi bulunamadı/ : /No panel subtasks are captured/)
    ).toBeVisible()
    const accept = page.getByRole('checkbox', {
      name: tr ? /Tüm uyarıları inceledim/ : /I reviewed every readiness warning/
    })
    const confirm = page.getByRole('button', {
      name: tr ? 'Onayla, oluştur ve indir' : 'Confirm, generate and download'
    })
    await accept.press('Space')
    await confirm.click()
    const refresh = page.getByRole('button', { name: tr ? 'Önizlemeyi yenile' : 'Refresh preview' })
    await expect(refresh).toBeVisible()
    await expect(confirm).toHaveCount(0)
    await expect(page.getByText(/DCC_PREVIEW_EXPIRED/)).toHaveCount(0)
    await refresh.click()
    await expect(page).toHaveURL(/dcc_job=dcc-refreshed/)
    await expect(accept).not.toBeChecked()
    await expect(confirm).toBeDisabled()
    expect(previews).toBe(1)
    expect(confirmations).toBe(1)
  })
}

test('DCC verifies a lost confirmation by reading the same job once', async ({ page }) => {
  await jiraShell(page)
  const preview = {
    id: 'dcc-job',
    title: 'DCC document',
    status: 'awaiting_confirmation',
    result_summary: { issue_key: 'DCC-123' }
  }
  await page.route('**/api/integrations/jira/jobs/create-document/preview/', (route) =>
    json(route, preview)
  )
  let confirmations = 0
  await page.route('**/api/integrations/jira/jobs/create-document/dcc-job/confirm/', (route) => {
    confirmations++
    return route.abort()
  })
  let reads = 0
  await page.route('**/api/jobs/dcc-job/', (route) => {
    reads++
    return json(route, { ...preview, status: 'succeeded', progress: 100 })
  })
  await page.goto('/app/jira?jira_tab=jira')
  await page.getByRole('textbox', { name: 'JIRA task URL or issue key' }).fill('DCC-123')
  await page.getByRole('button', { name: 'Review document preview' }).click()
  await page.getByRole('button', { name: 'Confirm, generate and download' }).click()
  await expect(page.getByRole('status').filter({ hasText: /^Completed$/ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirm, generate and download' })).toHaveCount(0)
  expect(reads).toBe(1)
  expect(confirmations).toBe(1)
})

test('DCC keeps the issue when a JIRA reconnect prompt is dismissed', async ({ page }) => {
  await jiraShell(page)
  let previews = 0
  await page.route('**/api/integrations/jira/jobs/create-document/preview/', (route) => {
    previews++
    return json(route, { detail: 'Reconnect to JIRA.', code: 'DCC_SESSION_INVALID' }, 409)
  })
  await page.goto('/app/jira?jira_tab=jira')
  const issue = page.getByRole('textbox', { name: 'JIRA task URL or issue key' })
  await issue.fill('DCC-123')
  await page.getByRole('button', { name: 'Review document preview' }).click()
  const dialog = page.getByRole('dialog', { name: 'Connect to JIRA' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(issue).toHaveValue('DCC-123')
  await page.getByRole('button', { name: 'Reconnect JIRA' }).click()
  await expect(dialog).toBeVisible()
  expect(previews).toBe(1)
})

test('mobile deep link selects Excel and keeps draft rows through field lookup failures', async ({
  page
}) => {
  await page.setViewportSize({ width: 400, height: 844 })
  await jiraShell(page)
  await page.goto('/app/jira?jira_tab=excelSubtask')
  await expect(page.getByRole('radio', { name: 'Excel' })).toBeChecked()
  await expect(page.locator('.n-select').first()).toContainText('Subtasks')
  await page.getByText('List', { exact: true }).click()
  const parent = page.getByRole('textbox', { name: 'Parent issue URL' })
  const summary = page.getByPlaceholder('Summary', { exact: true }).nth(1)
  await summary.fill('Keep this row')
  const fieldsUrl = '**/api/integrations/jira/subtasks/fields/'
  let calls = 0
  await page.route(fieldsUrl, (route) => {
    calls++
    if (calls > 2) return route.fallback()
    return route.fulfill({
      status: calls === 1 ? 502 : 409,
      json: {
        code: calls === 1 ? 'JIRA_SUBTASK_FIELDS_UNAVAILABLE' : 'JIRA_SESSION_REQUIRED',
        detail: 'Lookup unavailable'
      }
    })
  })
  await parent.fill('https://jira.test/browse/CHN-42')
  await page.getByRole('button', { name: 'Look up parent' }).click()
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load subtask fields' })
  await expect(alert).toBeVisible()
  await expect(
    page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ })
  ).toBeDisabled()
  await alert.getByRole('button', { name: 'Retry' }).click()
  const dialog = page.getByRole('dialog', { name: 'Connect to JIRA' })
  await dialog.locator('input').fill('fixture-session')
  await dialog.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(dialog).toBeHidden()
  await expect(parent).toHaveValue('https://jira.test/browse/CHN-42')
  await expect.poll(() => calls).toBe(3)
  await expect(page.getByText('Fields loaded for CHN-42.', { exact: true })).toBeVisible()
  await expect(summary).toHaveValue('Keep this row')
})

test('mobile install suggestion leaves Jira navigation and the shell tools usable', async ({
  page
}) => {
  await page.setViewportSize({ width: 400, height: 844 })
  await jiraShell(page)
  await page.goto('/app/jira?jira_tab=documents')
  const selector = page.locator('.n-select[aria-label="Jira tool"]')
  await expect(selector).toContainText('Documents')
  await page.evaluate(() =>
    window.dispatchEvent(new Event('beforeinstallprompt', { cancelable: true }))
  )
  const prompt = page.locator('.pwa-install-prompt')
  await expect(prompt).toBeVisible()
  const tools = await page.getByRole('navigation', { name: 'Application tools' }).boundingBox()
  const suggestion = await prompt.boundingBox()
  expect(suggestion!.y).toBeGreaterThanOrEqual(tools!.y + tools!.height)
  await selector.click()
  await page.locator('.n-base-select-option').filter({ hasText: 'DCC Creator' }).click()
  await expect(page.getByRole('button', { name: 'Review document preview' })).toBeVisible()
  await expect(page).toHaveURL(/jira_tab=jira/)
  await page.getByRole('button', { name: 'Dismiss install suggestion' }).click()
  await expect(prompt).toHaveCount(0)
  await page.getByRole('button', { name: 'Connected' }).click()
  await expect(page).toHaveURL(/integrations.*connect=jira/)
})

for (const language of ['en', 'tr']) {
  test(`Excel recovery uses physical rows and rechecks a corrected workbook without submitting (${language})`, async ({
    page
  }) => {
    const tr = language === 'tr'
    await page.setViewportSize({ width: tr ? 400 : 1366, height: 850 })
    await jiraShell(page)
    await page.route('**/api/users/preferences/', (route) =>
      json(route, { theme: tr ? 'dark' : 'light', language })
    )
    let inspections = 0
    let submissions = 0
    await page.route('**/api/integrations/jira/subtasks/workbook/', (route) => {
      expect(route.request().postData()).toContain('CHN-42')
      inspections++
      return json(route, { columns: ['Summary', 'Description'] })
    })
    await page.route('**/api/integrations/jira/subtasks/jobs/', (route) => {
      submissions++
      return json(
        route,
        {
          code: 'JIRA_WORKBOOK_ROWS_INVALID',
          detail: 'Check the rows.',
          request_id: 'hidden-reference',
          errors: {
            row_count: 3,
            issues: [12, 18, 24].map((row) => ({ row, column: 'Summary', reason: 'required' }))
          }
        },
        400
      )
    })
    await page.goto('/app/jira?jira_tab=excelSubtask')
    const file = {
      name: 'tasks.xlsx',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from('mocked-workbook')
    }
    await expect(page.locator('.excel-upload')).toHaveCount(0)
    const parent = page.getByRole('textbox', { name: 'Parent issue URL' })
    await parent.fill('https://jira.test/browse/CHN-42')
    await parent.press('Enter')
    await page.locator('.excel-upload input[type=file]').setInputFiles(file)
    await page.getByRole('button', { name: 'Create subtasks for CHN-42' }).click()
    const alert = page
      .getByRole('alert')
      .filter({ hasText: tr ? '3 satırda' : '3 rows need correction' })
    await expect(alert).toContainText('Summary')
    await expect(alert).toContainText(tr ? '12, 18 ve 24' : '12, 18, and 24')
    await expect(page.getByRole('button', { name: 'Create subtasks for CHN-42' })).toBeDisabled()
    await expect(alert).not.toContainText('JIRA_WORKBOOK_ROWS_INVALID')
    await alert.getByRole('button', { name: tr ? 'Teknik detaylar' : 'Technical details' }).click()
    await expect(alert).toContainText('JIRA_WORKBOOK_ROWS_INVALID')
    await expect(alert).not.toContainText('hidden-reference')
    await alert
      .getByRole('button', { name: tr ? 'Hatalı satırları göster' : 'Show affected rows' })
      .press('Enter')
    await expect(page.getByText(tr ? '24. satır · Summary' : 'Row 24 · Summary')).toBeVisible()
    const chooser = page.waitForEvent('filechooser')
    await alert
      .getByRole('button', { name: tr ? 'Düzeltilmiş dosyayı yükle' : 'Upload corrected file' })
      .click()
    await (await chooser).setFiles({ ...file, name: 'corrected.xlsx' })
    await expect.poll(() => inspections).toBe(2)
    await expect(alert).toBeHidden()
    await expect(parent).toHaveValue('https://jira.test/browse/CHN-42')
    await expect(page.getByRole('button', { name: 'Create subtasks for CHN-42' })).toBeEnabled()
    expect(submissions).toBe(1)
  })
}

async function jiraShell(
  page: Page,
  contentReady: Promise<void> = Promise.resolve(),
  fieldMetadata: IJiraField[] = fields
) {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.text().includes('Failed to resolve component')) errors.push(message.text())
  })
  const state = {
    content: {
      version: 0,
      lists: [
        {
          title: 'Review checklist',
          fields: [fields[0]],
          list: [
            { summary: 'Review one', fields: { description: 'Details one' } },
            { summary: 'Review two', fields: { description: 'Details two' } }
          ]
        },
        { title: 'Release checklist', fields: [], list: [{ summary: 'Release' }] }
      ] as ISubtaskListItem[]
    },
    failSave: false,
    saveReady: null as Promise<void> | null,
    created: null as unknown,
    workbookBody: ''
  }
  await page.route('**/api/integrations/jira/projects/?availability=1', (route) =>
    json(route, { jira: true, office: true })
  )
  await page.route('**/api/session/', (route) =>
    json(route, {
      state: 'authenticated',
      user: {
        id: 7,
        username: 'operator',
        is_staff: true,
        permissions: [
          { codename: 'use_jira_watcher', content_type: { app_label: 'integrations' } },
          { codename: 'use_jira_subtasks', content_type: { app_label: 'integrations' } },
          { codename: 'use_jira_dcc', content_type: { app_label: 'integrations' } },
          { codename: 'use_jira_documents', content_type: { app_label: 'integrations' } }
        ],
        is_superuser: false
      }
    })
  )
  await page.route('**/api/users/preferences/', (route) => json(route, { theme: 'system' }))
  await page.route('**/api/integrations/jira/subtasks/saved-lists/', async (route) => {
    if (route.request().method() === 'PUT') {
      if (state.saveReady) await state.saveReady
      if (state.failSave)
        return json(route, { detail: 'Saved lists could not be saved.', code: 'SAVE_FAILED' }, 503)
      const payload = route.request().postDataJSON()
      state.content = { lists: payload.lists, version: state.content.version + 1 }
    }
    await contentReady
    return json(route, state.content)
  })
  await page.route('**/api/releases/**', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/projects/', (route) =>
    json(route, [
      {
        slug: 'hys',
        name: 'HYS',
        capabilities: ['jira'],
        roles: { jira: 'operator', compliance: null, organization: null }
      }
    ])
  )
  await page.route('**/api/integrations/jira/session/', (route) =>
    json(route, { state: 'connected', expires_at: '2027-01-01T00:00:00Z' })
  )
  await page.route('**/api/integrations/jira/watcher/preferences/', (route) =>
    json(route, { outstanding_only: false, detail_fields: {}, component_fields: {} })
  )
  await page.route('**/api/integrations/jira/records/**', (route) =>
    json(route, { count: 0, next: null, previous: null, results: [] })
  )
  await page.route('**/api/integrations/jira/subtasks/fields/', (route) => {
    if (route.request().postDataJSON().include_summary) {
      expect(route.request().postDataJSON()).toEqual({
        issue: 'https://jira.test/browse/CHN-42',
        include_summary: true
      })
      return json(route, {
        issue: 'CHN-42',
        fields: [
          { id: 'summary', name: 'Summary', required: true, schema: { type: 'string' } },
          fields[0],
          { id: 'assignee', name: 'Assignee', schema: { type: 'user' } },
          fields[1]
        ]
      })
    }
    expect(route.request().postDataJSON()).toEqual({ issue: 'https://jira.test/browse/CHN-42' })
    return json(route, { issue: 'CHN-42', fields: fieldMetadata })
  })
  await page.route('**/api/integrations/jira/subtasks/workbook/', (route) =>
    json(route, { columns: ['Title', 'Details', 'Owner', 'Due'] })
  )
  await page.route('**/api/integrations/jira/subtasks/jobs/', (route) => {
    expect(route.request().headers()['idempotency-key']).toBeTruthy()
    if (route.request().headers()['content-type']?.includes('multipart')) {
      state.workbookBody = route.request().postData() || ''
    } else {
      state.created = route.request().postDataJSON()
    }
    expect(errors).toEqual([])
    return json(route, subtaskJob('queued'))
  })
  await page.route('**/api/jobs/subtask-job/', (route) => json(route, subtaskJob('succeeded')))
  return state
}

function subtaskJob(status: string) {
  return {
    id: 'subtask-job',
    kind: 'dcc.create_jira_subtasks',
    status,
    progress: status === 'succeeded' ? 100 : 0,
    message:
      status === 'succeeded' ? 'Subtasks created successfully.' : 'Preparing subtask creation...',
    result_summary: {}
  }
}

async function json(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function listAction(page: Page, name: string) {
  await page.getByRole('button', { name: 'List actions' }).click()
  await page.getByRole('menuitem', { name, exact: true }).click()
}

async function chooseList(page: Page, name: string) {
  await page.locator('.list-picker').click()
  await page.getByRole('textbox', { name: 'Subtask list' }).fill(name)
  await page.locator('.n-base-select-option:visible').filter({ hasText: name }).click()
  await expect(page.locator('.n-base-select-option:visible')).toHaveCount(0)
}

async function saveLists(page: Page) {
  // A disabled Save button also means an in-flight write, so await persistence
  // before inspecting the saved fixture rather than relying on rendering speed.
  const response = page.waitForResponse(
    (result) =>
      result.request().method() === 'PUT' &&
      new URL(result.url()).pathname === '/api/integrations/jira/subtasks/saved-lists/'
  )
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await response
}

test('reconnecting after an expired subtask submission keeps the draft without replaying the write', async ({
  page
}) => {
  await jiraShell(page)
  let attempts = 0
  await page.route('**/api/integrations/jira/subtasks/jobs/', (route) => {
    attempts++
    return route.fulfill({
      status: 409,
      json: { code: 'JIRA_SESSION_INVALID', detail: 'Session expired.' }
    })
  })
  await page.goto('/app/jira?jira_tab=subtask')
  await page
    .getByRole('textbox', { name: 'Parent issue URL' })
    .fill('https://jira.test/browse/CHN-42')
  await page.getByRole('textbox', { name: 'Parent issue URL' }).press('Enter')
  const summary = page.getByPlaceholder('Summary', { exact: true }).nth(1)
  await summary.fill('Keep my review')
  const create = page.getByRole('button', { name: /^Create (?:\d+ )?subtasks?(?: for CHN-42)?$/ })
  await create.click()
  const modal = page.getByRole('dialog', { name: 'Connect to JIRA' })
  await modal.locator('input').fill('fixture-session')
  await modal.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(modal).toBeHidden()
  await expect(summary).toHaveValue('Keep my review')
  await expect(create).toBeEnabled()
  expect(attempts).toBe(1)
})

test('without Office, an Excel deep link opens only manual subtasks', async ({ page }) => {
  await jiraShell(page)
  await page.route('**/api/integrations/jira/projects/?availability=1', (route) =>
    json(route, { jira: true, office: false })
  )
  await page.goto('/app/jira?jira_tab=excelSubtask')
  await expect(page.getByRole('textbox', { name: 'Parent issue URL' })).toBeVisible()
  await expect(page.getByRole('radio', { name: 'Excel' })).toHaveCount(0)
  await expect(page.getByText('Meeting Minutes', { exact: true })).toHaveCount(0)
  await expect(page.getByText('DCC Creator', { exact: true })).toHaveCount(0)
})

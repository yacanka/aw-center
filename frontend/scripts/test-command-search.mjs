import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildNavigationCommands,
  mergeRecentCommand,
  normalizeSearchText,
  prioritizeRecentCommands,
  selectQuickAccessCommands,
  searchNavigationCommands
} from '../src/app/services/commandSearch.ts'

const sources = [
  { label: 'Home', key: '/home', name: 'home' },
  {
    label: 'Workflow Accelerator',
    key: '/accelerator',
    children: [
      { label: 'Accelerator', key: '/accelerator', name: 'accelerator' },
      { label: 'Disabled', key: '/disabled', disabled: true }
    ]
  },
  { key: 'divider', type: 'divider' },
  { label: 'Powerpoint Gallery', key: '/pptxGallery', name: 'pptxgallery' }
]

test('flattens only navigable enabled leaves', () => {
  const commands = buildNavigationCommands(sources)
  assert.deepEqual(
    commands.map(({ path }) => path),
    ['/home', '/accelerator', '/pptxGallery']
  )
  assert.equal(commands[1].category, 'Workflow Accelerator')
})

test('matches Turkish aliases and accent-independent text', () => {
  const commands = buildNavigationCommands(sources)
  const workflowCommands = buildNavigationCommands([{ label: 'Job Center', key: '/jobs' }])
  const jiraCommands = buildNavigationCommands([{ label: 'Workspace', key: '/jira' }])
  assert.equal(searchNavigationCommands(commands, 'çeviri')[0].path, '/accelerator')
  assert.equal(searchNavigationCommands(workflowCommands, 'otomasyon')[0].path, '/jobs')
  assert.equal(searchNavigationCommands(jiraCommands, 'documents')[0].path, '/jira')
  assert.equal(searchNavigationCommands(jiraCommands, 'şablon')[0].path, '/jira')
  assert.equal(normalizeSearchText('İşlem Çözümü'), 'islem cozumu')
})

test('tolerates a small typo while preferring exact matches', () => {
  const commands = buildNavigationCommands(sources)
  assert.equal(searchNavigationCommands(commands, 'tranlator')[0].path, '/accelerator')
  assert.equal(searchNavigationCommands(commands, 'home')[0].path, '/home')
  assert.equal(
    searchNavigationCommands(buildNavigationCommands([{ label: 'Pdf', key: '/pdf' }]), 'ddf')
      .length,
    0
  )
})

test('prioritizes and updates bounded recent history', () => {
  const commands = buildNavigationCommands(sources)
  const ordered = prioritizeRecentCommands(commands, ['/accelerator', '/missing'])
  assert.equal(ordered[0].path, '/accelerator')
  assert.deepEqual(mergeRecentCommand(['/home', '/accelerator'], '/accelerator', 2), [
    '/accelerator',
    '/home'
  ])
})

test('builds home quick access from valid recent and authorized commands', () => {
  const commands = buildNavigationCommands(sources)
  const selected = selectQuickAccessCommands(commands, ['/accelerator', '/missing'], 2)
  assert.deepEqual(
    selected.map(({ path }) => path),
    ['/accelerator', '/pptxGallery']
  )
  assert.doesNotMatch(selected.map(({ path }) => path).join(' '), /\/home/)
})

test('respects the result limit', () => {
  const commands = buildNavigationCommands(sources)
  const manyCommands = buildNavigationCommands(
    Array.from({ length: 40 }, (_, index) => ({ label: `Tool ${index}`, key: `/tool-${index}` }))
  )
  assert.equal(searchNavigationCommands(commands, '', 2).length, 2)
  assert.equal(searchNavigationCommands(manyCommands, '', 10_000).length, 25)
})

test('finds the independent executive reporting area by Turkish reporting terms', () => {
  const commands = buildNavigationCommands([
    { label: 'Management Reports', key: '/management-reports' }
  ])
  assert.equal(searchNavigationCommands(commands, 'haftalik')[0]?.path, '/management-reports')
})

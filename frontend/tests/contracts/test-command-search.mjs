import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildNavigationCommands,
  mergeRecentCommand,
  normalizeSearchText,
  prioritizeRecentCommands,
  selectQuickAccessCommands,
  searchNavigationCommands,
  suggestApplications
} from '../../src/app/services/commandSearch.ts'

const sources = [
  { label: 'Home', key: '/home', name: 'home' },
  {
    label: 'DOORS',
    key: '/doors',
    children: [
      { label: 'Agent', key: '/doors/agent', name: 'agent' },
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
    ['/home', '/doors/agent', '/pptxGallery']
  )
  assert.equal(commands[1].category, 'DOORS')
})

test('matches Turkish aliases and accent-independent text', () => {
  const commands = buildNavigationCommands(sources)
  const workflowCommands = buildNavigationCommands([{ label: 'Job Center', key: '/jobs' }])
  const jiraCommands = buildNavigationCommands([{ label: 'Workspace', key: '/jira' }])
  const mailCommands = buildNavigationCommands([
    { label: 'Outlook Task', key: '/accelerator/outlook' }
  ])
  assert.equal(searchNavigationCommands(mailCommands, 'görev')[0].path, '/accelerator/outlook')
  assert.equal(searchNavigationCommands(mailCommands, 'çeviri').length, 0)
  assert.equal(searchNavigationCommands(commands, 'gereksinim')[0].path, '/doors/agent')
  assert.equal(searchNavigationCommands(workflowCommands, 'otomasyon')[0].path, '/jobs')
  assert.equal(searchNavigationCommands(jiraCommands, 'documents')[0].path, '/jira')
  assert.equal(searchNavigationCommands(jiraCommands, 'şablon')[0].path, '/jira')
  assert.equal(normalizeSearchText('İşlem Çözümü'), 'islem cozumu')
})

test('tolerates a small typo while preferring exact matches', () => {
  const commands = buildNavigationCommands(sources)
  assert.equal(searchNavigationCommands(commands, 'gereksnim')[0].path, '/doors/agent')
  assert.equal(searchNavigationCommands(commands, 'home')[0].path, '/home')
  assert.equal(
    searchNavigationCommands(buildNavigationCommands([{ label: 'Pdf', key: '/pdf' }]), 'ddf')
      .length,
    0
  )
})

test('prioritizes and updates bounded recent history', () => {
  const commands = buildNavigationCommands(sources)
  const ordered = prioritizeRecentCommands(commands, ['/doors/agent', '/missing'])
  assert.equal(ordered[0].path, '/doors/agent')
  assert.deepEqual(mergeRecentCommand(['/home', '/doors/agent'], '/doors/agent', 2), [
    '/doors/agent',
    '/home'
  ])
})

test('builds home quick access from valid recent and authorized commands', () => {
  const commands = buildNavigationCommands(sources)
  const selected = selectQuickAccessCommands(commands, ['/doors/agent', '/missing'], 2)
  assert.deepEqual(
    selected.map(({ path }) => path),
    ['/doors/agent', '/pptxGallery']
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

const homeCommands = buildNavigationCommands([
  ...sources,
  { label: 'Compare', key: '/compare' },
  { label: 'PDF Split', key: '/pdf/split' },
  { label: 'JIRA', key: '/jira' },
  { label: 'Job Center', key: '/jobs' },
  { label: 'Integration Hub', key: '/integrations' },
  { label: 'Media Converter', key: '/media-converter' },
  { label: 'Settings', key: '/settings' },
  { label: 'Outlook', key: '/accelerator/outlook' }
])

test('a unique full application name gives one local shortcut', () => {
  const tools = buildNavigationCommands([
    { label: 'Project Reports', key: '/management-reports' },
    { label: 'Projects', key: '/projects' }
  ])
  assert.deepEqual(
    suggestApplications(tools, '  PROJECT REPORTS  ').map((tool) => tool.path),
    ['/management-reports']
  )
})

test('local suggestions rank the requested action while typing Turkish or English prompts', () => {
  for (const [prompt, expected] of [
    ['karşıla', '/compare'],
    ['İki Excel dosyasını karşılaştırmak istiyorum', '/compare'],
    ['PDF dosyasını üçe bölmek istiyorum', '/pdf/split'],
    ['PDF parçala', '/pdf/split'],
    ['How can I compare two PDFs?', '/compare'],
    ['Toplantı tutanağı hazırlayacağım', '/jira'],
    ['JIRA alt görev oluştur', '/jira'],
    ['JIRA bağlantımı nereden kontrol edebilirim?', '/integrations'],
    ['Son işlemlerim', '/jobs'],
    ['Bir resmi başka bir formata dönüştürmek istiyorum', '/media-converter'],
    ['Sunumlarım', '/pptxGallery'],
    ['Şifremi değiştirmek istiyorum', '/settings'],
    ['How do I open an Outlook attachment?', '/accelerator/outlook'],
    ['karşılşatır', '/compare']
  ]) {
    assert.equal(suggestApplications(homeCommands, prompt)[0]?.path, expected, prompt)
  }
})

test('local suggestions stay within enabled commands, ignore filler and bound the result list', () => {
  for (const prompt of [' ', '!!!', 'nasıl yapabilirim', 'home', 'disabled', 'qwxzyzz']) {
    assert.deepEqual(suggestApplications(homeCommands, prompt), [], prompt)
  }
  assert.deepEqual(suggestApplications(buildNavigationCommands(sources), 'PDF böl'), [])
  const many = buildNavigationCommands(
    Array.from({ length: 10 }, (_, index) => ({ label: 'Tool ' + index, key: '/tool-' + index }))
  )
  assert.equal(suggestApplications(many, 'Tool').length, 3)
})

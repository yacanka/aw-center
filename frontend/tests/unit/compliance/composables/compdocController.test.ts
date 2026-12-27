import { flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'

const { get, remove } = vi.hoisted(() => ({ get: vi.fn(), remove: vi.fn() }))
vi.mock('@/shared/services/notify', () => ({ notifySuccess: vi.fn(), notifyError: vi.fn() }))
vi.mock('@/shared/api/http', () => ({
  apiClient: { get, delete: remove },
  isAuthenticationFailure: () => false
}))

import { notifyError } from '@/shared/services/notify'
import { createCompdocController } from '@/features/compliance/composables/compdocController'
import { useCompdocWorkspace } from '@/features/compliance/composables/workspace'
import { normalizeCompdoc } from '@/features/compliance/api/compdocContract'

it('drops the previous project before loading and ignores stale metadata on return', async () => {
  const store = createCompdocController()
  store.setProjectName('ozgur')
  store.acceptCreatedCompdoc({ id: 'old', project_slug: 'ozgur' })
  store.pagination.count = 12
  store.fieldsSchemaVersion = 3
  store.fieldsError = 'old error'
  get.mockResolvedValueOnce({ status: 200, data: { schema_version: 5, fields: [] } })
  const previous = store.fetchCompDocFields()
  store.setProjectName('hys')
  expect(store.getCompdocs).toEqual([])
  expect(store.pagination.count).toBe(0)
  expect(store.fieldsError).toBeNull()
  store.setProjectName('ozgur')
  await previous
  expect(store.fieldsSchemaVersion).toBe(0)
})

it('ignores old history after a round trip between projects', async () => {
  const store = createCompdocController()
  store.setProjectName('ozgur')
  get.mockResolvedValueOnce({ status: 200, data: [{ id: 'old' }] })
  const previous = store.fetchHistory('document')
  store.setProjectName('hys')
  store.setProjectName('ozgur')
  await expect(previous).resolves.toEqual([])
})

it('keeps the latest row when a detail response arrives after a save', async () => {
  const store = createCompdocController()
  store.setProjectName('ozgur')
  const document = { id: 'document', project_slug: 'ozgur', version: 1 }
  store.acceptCreatedCompdoc(document)
  get.mockResolvedValueOnce({ status: 200, data: document })
  const previous = store.fetchCompdoc(document.id)
  store.acceptUpdatedCompdoc({ ...document, version: 2 })
  await expect(previous).resolves.toMatchObject({ version: 2 })
  store.acceptUpdatedCompdoc(document)
  expect(store.getCompdocs[0].version).toBe(2)
})

it('keeps a linked document current outside the filtered page without adding it to the list', () => {
  const store = createCompdocController()
  store.setProjectName('ozgur')
  const workspace = useCompdocWorkspace(store)
  const linked = { id: 'linked', project_slug: 'ozgur', version: 1, document_name: 'Initial' }
  workspace.openWorkspace(normalizeCompdoc(linked))

  store.acceptUpdatedCompdoc({ ...linked, version: 2, document_name: 'Saved' })
  store.acceptUpdatedCompdoc({ ...linked, id: 'another' })
  store.acceptUpdatedCompdoc({ ...linked, project_slug: 'hys' })
  store.acceptUpdatedCompdoc(linked)
  expect(workspace.activeDocument.value).toMatchObject({ version: 2, document_name: 'Saved' })
  expect(store.getCompdocs).toEqual([])
  store.setProjectName('hys')
  expect(workspace.activeDocument.value).toBeNull()
})

it('rechecks dashboard membership after a document is created or its CAT changes', async () => {
  const matching = { id: 'existing', cat: 'A' }
  const page = (results: unknown[]) => ({
    status: 200,
    data: { results, count: results.length, next: null, previous: null }
  })
  get.mockResolvedValueOnce(page([matching])).mockResolvedValue(page([]))
  const store = createCompdocController()
  store.setProjectName('ozgur')
  await store.fetchCompdocs({ dashboard_cat: 'A', page: 1 })

  store.acceptCreatedCompdoc({ id: 'created', cat: 'B' })
  expect(store.getCompdocs.map((row) => row.id)).toEqual(['existing'])
  await flushPromises()
  expect(store.getCompdocs).toEqual([])

  get.mockResolvedValueOnce(page([matching]))
  await store.fetchCompdocs()
  store.acceptUpdatedCompdoc({ ...matching, cat: 'B' })
  expect(store.getCompdocs[0].cat).toBe('A')
  await flushPromises()
  expect(store.getCompdocs).toEqual([])
  expect(get.mock.lastCall?.[1].params).toEqual({ dashboard_cat: 'A', page: 1 })
})

function doc(version: number) {
  return { id: 'audit', project_slug: 'hys', version, document_name: 'revision' + version }
}

function list(...results: unknown[]) {
  return { status: 200, data: { results, count: results.length, next: null, previous: null } }
}

function delayGet() {
  let finish!: (value: unknown) => void
  get.mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)))
  return (value: unknown) => finish(value)
}

it.each(['detail', 'mutation', 'list'])(
  'a delayed %s cannot overwrite newer data',
  async (mode) => {
    get.mockReset().mockResolvedValue(list(doc(2)))
    const store = createCompdocController()
    const workspace = useCompdocWorkspace(store)
    store.setProjectName('hys')
    store.acceptCreatedCompdoc(doc(1))
    workspace.openWorkspace(store.getCompdocs[0])
    const finish = mode === 'mutation' ? null : delayGet()
    const late =
      mode === 'detail'
        ? store.fetchCompdoc('audit')
        : mode === 'list'
          ? store.fetchCompdocs()
          : null
    store.acceptUpdatedCompdoc(doc(3))
    if (late && finish) {
      finish(mode === 'detail' ? { status: 200, data: doc(2) } : list(doc(2)))
      const result = await late
      if (mode === 'detail') expect(result).toMatchObject({ version: 3 })
    } else store.acceptUpdatedCompdoc(doc(2))
    await flushPromises()
    const versions = [store.getCompdocs[0].version, workspace.activeDocument.value?.version]
    workspace.closeWorkspace()
    workspace.openWorkspace(store.getCompdocs[0])
    versions.push(workspace.activeDocument.value?.version)
    expect(versions).toEqual([3, 3, 3])
  }
)

it.each([{ page: 1 }, { search: 'revision', page: 2, dashboard_cat: '' }])(
  'reissues the first pending query %o and ignores its stale rows, count and completion',
  async (query) => {
    get.mockReset()
    const first = delayGet()
    const refresh = delayGet()
    const store = createCompdocController()
    store.setProjectName('hys')
    const pending = store.fetchCompdocs(query)
    store.acceptUpdatedCompdoc(doc(3))
    first(list(doc(1)))
    await pending
    expect(get).toHaveBeenCalledTimes(2)
    expect(get.mock.lastCall?.[1].params).toEqual(query)
    expect(store.isLoading).toBe(true)
    expect(store.getCompdocs).toEqual([])
    expect(store.pagination.count).toBe(0)
    refresh(list(doc(3)))
    await flushPromises()
    expect(store.isLoading).toBe(false)
    expect(store.getCompdocs[0].version).toBe(3)
    expect(store.pagination.count).toBe(1)
  }
)

it('keeps newer list data when opening a stale row and isolates project changes', async () => {
  get.mockReset().mockResolvedValueOnce(list(doc(3)))
  const store = createCompdocController()
  const workspace = useCompdocWorkspace(store)
  store.setProjectName('hys')
  await store.fetchCompdocs()
  workspace.openWorkspace(normalizeCompdoc(doc(1)))
  expect(store.selectedDocument?.version).toBe(3)
  const finish = delayGet()
  const pending = store.fetchCompdoc('audit')
  store.setProjectName('ozgur')
  expect(store.getCompdocs).toEqual([])
  store.acceptCreatedCompdoc({ ...doc(1), project_slug: 'ozgur' })
  finish({ status: 200, data: doc(4) })
  await expect(pending).rejects.toThrow()
  workspace.openWorkspace(normalizeCompdoc(doc(4)))
  expect(workspace.activeDocument.value).toBeNull()
  expect(store.getCompdocs[0].version).toBe(1)
})

it('keeps loading owned by the newest query after deletion and discards older completions', async () => {
  get.mockReset()
  const first = delayGet()
  const refresh = delayGet()
  const newest = delayGet()
  const store = createCompdocController()
  store.setProjectName('hys')
  store.acceptCreatedCompdoc(doc(1))
  const pending = store.fetchCompdocs()
  remove.mockResolvedValueOnce({ status: 204 })
  await store.deleteCompdoc('audit', 1)
  expect(store.isLoading).toBe(true)
  const current = store.fetchCompdocs({ search: 'another' })
  first(list(doc(1)))
  refresh(list(doc(1)))
  await pending
  await flushPromises()
  expect(store.getCompdocs).toEqual([])
  expect(store.isLoading).toBe(true)
  newest(list({ ...doc(1), id: 'another' }))
  await current
  expect(store.isLoading).toBe(false)
  expect(store.getCompdocs.map((row) => row.id)).toEqual(['another'])
})

it('coalesces filtered writes without losing a newer query or leaking rows into its results', async () => {
  get.mockReset().mockResolvedValue(list())
  const store = createCompdocController()
  store.setProjectName('hys')
  await store.fetchCompdocs({ search: 'absent' })
  store.acceptCreatedCompdoc(doc(1))
  store.acceptUpdatedCompdoc(doc(3))
  expect(store.getCompdocs).toEqual([])
  await store.fetchCompdocs({ search: 'another' })
  await flushPromises()
  expect(get).toHaveBeenCalledTimes(2)
  expect(get.mock.lastCall?.[1].params).toEqual({ search: 'another' })
  expect(store.getCompdocs).toEqual([])
})

it.each([
  'same',
  'different',
  'another document',
  'unchanged',
  'refresh before confirmation',
  'refresh during deletion'
])('delete completion respects the %s workspace selection', async (scenario) => {
  let confirm!: () => Promise<void>
  let finish!: (value: unknown) => void
  vi.stubGlobal('window', {
    $dialog: {
      error: (options: { onPositiveClick: typeof confirm }) => {
        confirm = options.onPositiveClick
        return {}
      }
    }
  })
  try {
    remove.mockReset().mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)))
    const store = createCompdocController()
    const workspace = useCompdocWorkspace(store)
    store.setProjectName('hys')
    const original = store.acceptCreatedCompdoc(doc(1))
    workspace.openWorkspace(original)
    const refreshing = scenario.startsWith('refresh')
    get.mockReset().mockResolvedValueOnce(list(doc(2)))
    const finishDetail = delayGet()
    const refresh = refreshing ? workspace.refreshWorkspaceDocument() : null
    await flushPromises()
    const displayed = workspace.activeDocument.value
    if (!displayed?.version) throw new Error('Expected an active versioned document')
    expect(displayed.version).toBe(refreshing ? 2 : 1)
    workspace.confirmDocumentDeletion(displayed)
    async function resolveDetail() {
      finishDetail({ status: 200, data: doc(2) })
      await refresh
    }
    if (scenario === 'refresh before confirmation') await resolveDetail()
    const pending = confirm()
    if (scenario === 'refresh during deletion') await resolveDetail()
    expect(remove).toHaveBeenCalledWith('projects/hys/compliance-documents/audit/', {
      data: { version: displayed.version, confirm_document_id: 'audit' }
    })
    await confirm()
    expect(remove).toHaveBeenCalledTimes(1)
    const another = scenario === 'another document'
    if (scenario === 'same' || scenario === 'different' || another) {
      workspace.closeWorkspace()
      if (scenario === 'different') store.setProjectName('ozgur')
      workspace.openWorkspace(
        normalizeCompdoc({
          ...doc(1),
          id: another ? 'second' : 'audit',
          project_slug: store.projectName
        })
      )
    }
    get.mockReset().mockResolvedValue(list())
    finish({ status: 204 })
    await pending
    await flushPromises()
    expect(workspace.workspaceVisible.value).toBe(scenario === 'different' || another)
    if (scenario === 'different') expect(workspace.activeDocument.value?.project).toBe('ozgur')
    if (another) expect(workspace.activeDocument.value?.id).toBe('second')
  } finally {
    vi.unstubAllGlobals()
  }
})

it('prevents stale detail and edit responses from reviving a deleted document', async () => {
  get
    .mockReset()
    .mockResolvedValueOnce(list(doc(1)))
    .mockResolvedValueOnce({ status: 200, data: doc(2) })
    .mockResolvedValue(list())
  remove.mockResolvedValueOnce({ status: 204 })
  const store = createCompdocController()
  const workspace = useCompdocWorkspace(store)
  store.setProjectName('hys')
  await store.fetchCompdocs({ search: 'revision' })
  const detail = await store.fetchCompdoc('audit')
  expect(store.getCompdocs[0].version).toBe(1)
  const finishDetail = delayGet()
  const staleDetail = store.fetchCompdoc('audit')
  await store.deleteCompdoc('audit', 2)
  finishDetail({ status: 200, data: doc(2) })
  await expect(staleDetail).rejects.toThrow()
  store.acceptUpdatedCompdoc(doc(2))
  await flushPromises()
  workspace.openWorkspace(detail)
  expect(workspace.activeDocument.value).toBeNull()
  expect(store.getCompdocs).toEqual([])
})

it('keeps the row and selected document when deletion is rejected', async () => {
  const store = createCompdocController()
  store.setProjectName('hys')
  const workspace = useCompdocWorkspace(store)
  workspace.openWorkspace(store.acceptCreatedCompdoc(doc(2)))
  remove.mockRejectedValueOnce({
    response: { status: 409, data: { code: 'VERSION_CONFLICT', detail: 'Document changed.' } }
  })
  await expect(store.deleteCompdoc('audit', 2)).rejects.toMatchObject({ status: 409 })
  expect(store.getCompdocs.map((row) => row.id)).toEqual(['audit'])
  expect(workspace.activeDocument.value?.version).toBe(2)
  expect(store.isLoading).toBe(false)
})

const invalidPage = {
  response: { status: 404, data: { code: 'NOT_FOUND', detail: 'Invalid page.' } }
}
const secondPage = { page: 2, page_size: 8, search: 'revision', ordering: '-id', dashboard_cat: '' }

it('retries a deleted last page only once and reports a failed retry', async () => {
  const store = createCompdocController()
  store.setProjectName('hys')
  get
    .mockReset()
    .mockResolvedValueOnce(list(doc(1)))
    .mockRejectedValue(invalidPage)
  vi.mocked(notifyError).mockClear()
  await store.fetchCompdocs(secondPage)
  remove.mockResolvedValueOnce({ status: 204 })
  await store.deleteCompdoc('audit', 1)
  await flushPromises()
  expect(get.mock.calls.map(([, config]) => config.params)).toEqual([
    secondPage,
    secondPage,
    { ...secondPage, page: 1 }
  ])
  expect(notifyError).toHaveBeenCalledExactlyOnceWith('Invalid page.')
  expect(store.isLoading).toBe(false)
})

it.each(['new query', 'new scope', 'new query during retry'])(
  'ignores stale page recovery after a %s',
  async (scenario) => {
    const store = createCompdocController()
    store.setProjectName('hys')
    get.mockReset().mockResolvedValueOnce(list(doc(1)))
    vi.mocked(notifyError).mockClear()
    await store.fetchCompdocs(secondPage)
    const retry = scenario === 'new query during retry'
    if (retry) get.mockRejectedValueOnce(invalidPage)
    const stale = delayGet()
    store.acceptUpdatedCompdoc(doc(2))
    await flushPromises()
    if (scenario === 'new scope') {
      store.setProjectName('ozgur')
      store.setProjectName('hys')
    }
    const current = delayGet()
    const pending = store.fetchCompdocs({ page: 3, search: 'new' })
    stale(retry ? list(doc(1)) : Promise.reject(invalidPage))
    await flushPromises()
    expect(store.lastQuery).toEqual({ page: 3, search: 'new' })
    expect(store.isLoading).toBe(true)
    expect(get).toHaveBeenCalledTimes(retry ? 4 : 3)
    expect(notifyError).not.toHaveBeenCalled()
    current(list({ ...doc(3), id: 'new' }))
    await pending
    expect(store.getCompdocs.map((row) => row.id)).toEqual(['new'])
  }
)

it.each([404, 500])('does not retry an unrelated %i on refresh', async (status) => {
  const store = createCompdocController()
  store.setProjectName('hys')
  get
    .mockReset()
    .mockResolvedValueOnce(list(doc(1)))
    .mockRejectedValue({
      response: { status, data: { code: 'NOT_FOUND', detail: 'Missing project.' } }
    })
  vi.mocked(notifyError).mockClear()
  await store.fetchCompdocs(secondPage)
  store.acceptUpdatedCompdoc(doc(2))
  await flushPromises()
  expect(get).toHaveBeenCalledTimes(2)
  expect(notifyError).toHaveBeenCalledExactlyOnceWith('Missing project.')
  expect(store.lastQuery).toEqual(secondPage)
})

import { effectScope } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createDdfController } from '@/features/tools/composables/ddfController'
import { registerErrorLanguage } from '@/shared/api/errorLanguage'
import { classifications, commentPreview, ddfDraft, type IDdf } from '@/features/tools/models/ddf'
import { notifyError, notifySuccess } from '@/shared/services/notify'

const { get, post, patch, remove } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn()
}))
vi.mock('@/shared/api/http', () => ({
  apiClient: { get, post, patch, delete: remove },
  isAuthenticationFailure: () => false
}))
vi.mock('@/shared/services/notify', () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }))

const document: IDdf = {
  id: 12,
  project: 'A',
  doc_name: 'Test',
  doc_no: '1',
  doc_issue: 'A',
  date: '2026-04-01',
  commentor: 'Author',
  comments: [['1', '', 'Review']],
  comment_types: [],
  comments_revision: 'original'
}

function page(count: number, ...ids: number[]) {
  return {
    status: 200,
    data: { count, results: ids.map((id) => ({ ...document, id })), previous: null, next: null }
  }
}

function pending<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { resolve, promise }
}

function setup() {
  const scope = effectScope()
  const store = scope.run(createDdfController)!
  return { scope, store }
}

const query = { page: 2, page_size: 10, project: 'A' }

beforeEach(() => vi.resetAllMocks())

describe('DDF list and writes', () => {
  it('ignores stale rows, loading and counts while the newer page is pending', async () => {
    const { scope, store } = setup()
    const late = pending<ReturnType<typeof page>>()
    const fresh = pending<ReturnType<typeof page>>()
    get.mockReturnValueOnce(late.promise).mockReturnValueOnce(fresh.promise)
    const first = store.fetchDdf()
    const second = store.fetchDdf(query)
    late.resolve(page(1, 1))
    await first
    expect(store.isLoading).toBe(true)
    expect(store.getList).toEqual([])
    fresh.resolve(page(11, 12))
    await second
    expect(store.getList).toEqual([document])
    expect(store.pagination.count).toBe(11)
    expect(store.isLoading).toBe(false)
    scope.stop()
  })

  it('clamps the last page after deletion and uses the server total and active filters', async () => {
    const { scope, store } = setup()
    get.mockResolvedValueOnce(page(11, 12)).mockResolvedValueOnce(page(10, 11, 10))
    await store.fetchDdf(query)
    remove.mockResolvedValue({ status: 204 })
    await store.deleteDdf(12)
    expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: { ...query, page: 1 } })
    expect(store.currentPage).toBe(1)
    expect(store.pagination.count).toBe(10)
    expect(store.getList.map((row) => row.id)).toEqual([11, 10])
    scope.stop()
  })

  it('does not optimistically insert created or imported rows outside the query', async () => {
    const { scope, store } = setup()
    get.mockResolvedValue(page(11, 12))
    await store.fetchDdf(query)
    post.mockResolvedValue({ status: 201, data: { ...document, id: 42, project: 'B' } })
    await store.createDdf({ ...ddfDraft(document), project: 'B', comments: [] })
    await store.uploadDdf(new FormData())
    expect(get.mock.calls.map(([, config]) => config.params)).toEqual([query, query, query])
    expect(store.getList).toEqual([document])
    expect(store.pagination.count).toBe(11)
    scope.stop()
  })

  it('displays the delete-all response message and resets metadata without dropping filters', async () => {
    const { scope, store } = setup()
    get.mockResolvedValueOnce(page(11, 12)).mockResolvedValueOnce(page(0))
    await store.fetchDdf(query)
    remove.mockResolvedValue({ status: 200, data: { message: '11 records deleted successfully.' } })
    await store.deleteDdfs()
    expect(notifySuccess).toHaveBeenCalledWith('11 records deleted successfully.')
    expect(store.getList).toEqual([])
    expect(store.pagination.count).toBe(0)
    expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: { ...query, page: 1 } })
    scope.stop()
  })

  it('shows a translated structured DDF location without echoing input or retrying the upload', async () => {
    const { scope, store } = setup()
    const restore = registerErrorLanguage(() => 'tr')
    try {
      post.mockRejectedValueOnce({
        response: {
          status: 400,
          data: {
            code: 'DDF_IMPORT_INVALID',
            detail: 'Invalid heading',
            errors: { row: 3, cell: 2 }
          }
        }
      })
      const result = await store.uploadDdf(new FormData())
      expect(result).toMatchObject({
        ok: false,
        code: 'DDF_IMPORT_INVALID',
        feedback: 'DDF tablosunda 3. satırın 2. hücresindeki eksik başlığı tamamlayın.'
      })
      expect(post).toHaveBeenCalledOnce()
      expect(notifyError).not.toHaveBeenCalled()
    } finally {
      restore()
      scope.stop()
    }
  })

  it('refreshes the filtered rows after assessment and sends only the saved source', async () => {
    const { scope, store } = setup()
    const assessed = page(11, 12)
    assessed.data.results[0].comment_types = ['Teknik Görüş']
    get.mockResolvedValueOnce(page(11, 12)).mockResolvedValueOnce(assessed)
    await store.fetchDdf(query)
    const result = ['[Teknik Görüş] Review']
    post.mockResolvedValueOnce({ status: 200, data: result })
    expect(await store.assessment(document)).toEqual({ ok: true, data: result })
    expect(post).toHaveBeenCalledWith('tools/ddf/assessment/', {
      id: 12,
      comments: document.comments
    })
    expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: query })
    expect(store.getList[0].comment_types).toEqual(['Teknik Görüş'])
    scope.stop()
  })

  it('does not mark a completed save as failed when a refresh fails, then retries the same query', async () => {
    const { scope, store } = setup()
    get
      .mockResolvedValueOnce(page(11, 12))
      .mockRejectedValueOnce({
        response: { status: 500, data: { code: 'ERROR', detail: 'Reload failed.' } }
      })
      .mockResolvedValueOnce(page(11, 12))
    await store.fetchDdf(query)
    patch.mockResolvedValue({ status: 200, data: { ...document, doc_name: 'Changed' } })
    const result = await store.updateDdf(12, { doc_name: 'Changed' })
    expect(result.ok).toBe(true)
    expect(patch).toHaveBeenCalledExactlyOnceWith('tools/ddf/12/', { doc_name: 'Changed' })
    expect(store.listError).toBe('Reload failed.')
    expect(store.isLoading).toBe(false)
    await store.fetchDdf()
    expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: query })
    expect(store.listError).toBe('')
    scope.stop()
  })

  it('returns a typed error and permits retry after a failed action', async () => {
    const { scope, store } = setup()
    post.mockRejectedValueOnce({
      response: {
        status: 403,
        data: { code: 'INTEGRATION_CONNECTION_REQUIRED', detail: 'Connect AI.' }
      }
    })
    const result = await store.assessment(document)
    expect(result).toMatchObject({ ok: false, code: 'INTEGRATION_CONNECTION_REQUIRED' })
    expect(notifyError).toHaveBeenCalledExactlyOnceWith('Connect AI.')
    expect(get).not.toHaveBeenCalled()
    post.mockResolvedValueOnce({ status: 200, data: ['[Teknik Görüş] Review'] })
    get.mockResolvedValueOnce(page(1, 12))
    expect((await store.assessment(document)).ok).toBe(true)
    scope.stop()
  })

  it('drops overlapping submissions and late notifications when leaving the route', async () => {
    const { scope, store } = setup()
    const late = pending<{ status: number }>()
    remove.mockReturnValue(late.promise)
    const first = store.deleteDdf(12)
    const second = store.deleteDdf(12)
    scope.stop()
    late.resolve({ status: 204 })
    await Promise.all([first, second])
    expect(remove).toHaveBeenCalledTimes(1)
    expect(get).not.toHaveBeenCalled()
    expect(notifySuccess).not.toHaveBeenCalled()
  })

  it('does not associate stale labels by index or submit blank and malformed rows', async () => {
    const { scope, store } = setup()
    const old = { ...document, comment_types: ['Teknik Görüş', 'Bilgi Görüşü'] }
    expect(commentPreview(old)).toEqual(['Review'])
    expect(classifications(old)).toEqual([])
    for (const comments of [
      [],
      [['1', '', '   ']],
      ['string'],
      [{ date: '2026-12-01', 2: 'Review' }]
    ]) {
      const result = await store.assessment({ ...document, comments })
      expect(result.ok).toBe(false)
    }
    expect(post).not.toHaveBeenCalled()
    scope.stop()
  })

  it('refreshes a conflict without repeating the comment edit', async () => {
    const { scope, store } = setup()
    get.mockResolvedValueOnce(page(11, 12)).mockResolvedValueOnce(page(11, 13))
    await store.fetchDdf(query)
    patch.mockRejectedValueOnce({
      response: {
        status: 409,
        data: { code: 'DDF_COMMENTS_CONFLICT', detail: 'Reload and retry.' }
      }
    })
    const result = await store.updateDdf(12, { comments: [], comments_revision: 'original' })
    expect(result).toEqual({ ok: false, code: 'DDF_COMMENTS_CONFLICT' })
    expect(store.getList.map((row) => row.id)).toEqual([13])
    expect(patch).toHaveBeenCalledTimes(1)
    expect(notifySuccess).not.toHaveBeenCalled()
    scope.stop()
  })

  it('uses the latest query if a different filter is selected while a save is in progress', async () => {
    const { scope, store } = setup()
    get.mockResolvedValueOnce(page(11, 12))
    await store.fetchDdf(query)
    const lagging = pending<ReturnType<typeof page>>()
    get.mockReturnValueOnce(lagging.promise).mockResolvedValueOnce(page(1, 11))
    const update = pending<{ data: IDdf }>()
    patch.mockReturnValueOnce(update.promise)
    const action = store.updateDdf(12, { doc_name: 'New' })
    const newQuery = { project: 'Other', page: 1, page_size: 25 }
    const reading = store.fetchDdf(newQuery)
    update.resolve({ data: document })
    await action
    expect(get).toHaveBeenLastCalledWith('tools/ddf/', { params: newQuery })
    lagging.resolve(page(6, 15))
    await reading
    expect(store.getList.map((row) => row.id)).toEqual([11])
    expect(store.pagination.count).toBe(1)
    expect(store.isLoading).toBe(false)
    scope.stop()
  })
})

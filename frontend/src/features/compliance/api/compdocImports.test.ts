import { beforeEach, describe, expect, it, vi } from 'vitest'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))

import {
  confirmCompdocImport,
  previewCompdocImport,
  confirmDoorsImport,
  fetchDoorsImportSource,
  previewDoorsImport
} from '@/features/compliance/api/compdocImports'

describe('compliance DOORS import API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('keeps source, preview, and confirmation project-scoped', async () => {
    const collection = 'projects/ozgur/compliance-documents/'
    const mapping = { 'Document Title': 'document_name', 'Cover Code': 'cover_page_no' }
    http.get.mockResolvedValue({ data: { job_id: 'job-1' } })
    http.post.mockResolvedValue({ data: { confirmation_token: 'signed' } })

    await fetchDoorsImportSource(collection, 'job-1')
    await previewDoorsImport(collection, 'job-1', mapping)
    await confirmDoorsImport(collection, 'job-1', mapping, 'signed')

    expect(http.get).toHaveBeenCalledWith(
      'projects/ozgur/compliance-documents/imports/doors/sources/job-1/',
      { timeout: expect.any(Number) }
    )
    expect(http.post.mock.calls.map(([url, body]) => [url, body])).toEqual([
      [
        'projects/ozgur/compliance-documents/imports/doors/preview/',
        { job_id: 'job-1', mapping, progress_id: undefined }
      ],
      [
        'projects/ozgur/compliance-documents/imports/doors/confirm/',
        { job_id: 'job-1', mapping, confirmation_token: 'signed', progress_id: undefined }
      ]
    ])
  })
})

describe('Excel manual mapping API', () => {
  it('stops progress polling and ignores a late response when the import scope ends', async () => {
    vi.useFakeTimers()
    try {
      vi.clearAllMocks()
      const request = new AbortController()
      const observer = vi.fn()
      const post = Promise.withResolvers<unknown>()
      const progress = Promise.withResolvers<unknown>()
      http.post.mockReturnValueOnce(post.promise)
      http.get.mockReturnValueOnce(progress.promise)
      const pending = previewCompdocImport(
        'collection/',
        new File([], 'upload.xlsx'),
        undefined,
        observer,
        request.signal
      )
      await vi.advanceTimersByTimeAsync(750)
      const polling = http.get.mock.lastCall![1].signal
      request.abort()
      expect(polling.aborted).toBe(true)
      progress.resolve({ data: { progress: { phase: 'reading', percentage: 10 } } })
      await vi.advanceTimersByTimeAsync(3_000)
      post.resolve({ data: {} })
      await pending
      expect(observer).toHaveBeenCalledOnce()
      expect(http.get).toHaveBeenCalledOnce()
      expect(vi.getTimerCount()).toBe(0)
    } finally {
      vi.useRealTimers()
    }
  })

  it('sends exact column links with preview and confirmation multipart data', async () => {
    http.post.mockClear()
    http.post.mockResolvedValue({ data: {} })
    const file = new File(['workbook'], 'documents.xlsx')
    const mapping = { ' Custom title ': 'document_name' }
    await previewCompdocImport('collection/', file, mapping)
    await confirmCompdocImport('collection/', file, 'reviewed', mapping)
    const preview = http.post.mock.calls[0][1] as FormData
    const confirm = http.post.mock.calls[1][1] as FormData
    expect(preview.get('mapping')).toBe(JSON.stringify(mapping))
    expect(confirm.get('mapping')).toBe(JSON.stringify(mapping))
    expect(confirm.get('confirmation_token')).toBe('reviewed')
    expect(preview.has('confirmation_token')).toBe(false)
  })

  it('reports actual progress while the import is still pending after 10 seconds', async () => {
    vi.useFakeTimers()
    try {
      const file = new File(['workbook'], 'documents.xlsx')
      const observer = vi.fn()
      let finish!: (value: { data: object }) => void
      http.post.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
      http.get.mockResolvedValue({
        data: { progress: { phase: 'validating', percentage: 52, processed: 400, total: 800 } }
      })

      const pending = previewCompdocImport('collection/', file, undefined, observer)
      const [, data, options] = http.post.mock.lastCall!
      expect(options.timeout).toBeGreaterThan(10_000)
      options.onUploadProgress({ loaded: 50, total: 100 })
      expect(observer).toHaveBeenLastCalledWith(
        expect.objectContaining({ phase: 'uploading', percentage: 5 })
      )
      await vi.advanceTimersByTimeAsync(11_000)
      expect(http.get).toHaveBeenCalledWith(
        `collection/imports/progress/${data.get('progress_id')}/`,
        expect.objectContaining({ signal: expect.any(AbortSignal) })
      )
      expect(observer).toHaveBeenLastCalledWith({
        phase: 'validating',
        percentage: 52,
        processed: 400,
        total: 800
      })
      finish({ data: {} })
      await pending
      expect(observer).toHaveBeenLastCalledWith({ phase: 'complete', percentage: 100 })
      const polls = http.get.mock.calls.length
      await vi.advanceTimersByTimeAsync(2000)
      expect(http.get).toHaveBeenCalledTimes(polls)
    } finally {
      vi.useRealTimers()
    }
  })
})

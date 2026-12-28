import { expect, it, vi } from 'vitest'
import {
  checkQuality,
  exportQuality,
  qualityFilters
} from '@/features/compliance/api/compdocQuality'
import { updatePublicationStage } from '@/features/compliance/api/compdocStatuses'

const post = vi.hoisted(() => vi.fn())
const patch = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: { post, patch } }))

it('keeps the full filtered scope across pages, including unspecified CAT and repeated panel filters', () => {
  expect(
    qualityFilters({
      page: 5,
      page_size: 10,
      ordering: 'document_no',
      panel: [2, 7],
      dashboard_cat: '',
      search: '',
      missing_cover_page: false,
      status: []
    })
  ).toEqual({ panel: ['2', '7'], dashboard_cat: '', missing_cover_page: 'false' })
})

it('checks and exports the same selection under the active project with cancellation', async () => {
  const data = { checked: 1, affected: 0, results: [] }
  const blob = new Blob(['xlsx'])
  const signal = new AbortController().signal
  const request = { scope: 'selected' as const, ids: ['doc-1'] }
  post.mockResolvedValueOnce({ data }).mockResolvedValueOnce({ data: blob })
  expect(await checkQuality('sample', request, signal)).toEqual(data)
  expect(await exportQuality('sample', request, signal)).toBe(blob)
  expect(post).toHaveBeenNthCalledWith(
    1,
    'projects/sample/compliance-documents/quality/check/',
    request,
    { signal }
  )
  expect(post).toHaveBeenNthCalledWith(
    2,
    'projects/sample/compliance-documents/quality/export/',
    request,
    { signal, responseType: 'blob' }
  )
})

it('sends the previous publication stage with a manager change', async () => {
  patch.mockResolvedValueOnce({ data: { publication_stage: 'post' } })
  await updatePublicationStage('sample', 'abcd', 'unknown', 'post')
  expect(patch).toHaveBeenCalledWith('projects/sample/compliance-documents/statuses/abcd/', {
    previous_stage: 'unknown',
    publication_stage: 'post'
  })
})

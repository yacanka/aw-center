import { flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'

const get = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/http', () => ({ apiClient: { get } }))

import { createCompdocController } from './compdocController'
import { useCompdocWorkspace } from './workspace'
import { normalizeCompdoc } from '../api/compdocContract'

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

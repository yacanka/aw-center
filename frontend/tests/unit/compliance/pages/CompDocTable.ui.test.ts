// @vitest-environment jsdom
import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import CompDocTable from '@/features/compliance/pages/CompDocTable.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'
import CompDocBulkNumbering from '@/features/compliance/components/CompDocBulkNumbering.vue'

const { get, notifyError } = vi.hoisted(() => ({ get: vi.fn(), notifyError: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: { get }, isAuthenticationFailure: () => false }))
vi.mock('@/shared/services/notify', () => ({ notifyError, notifySuccess: vi.fn() }))
vi.mock('@/features/projects/stores/projectCatalog', () => ({
  useProjectCatalogStore: () => ({
    status: 'ready',
    hasManagementRole: () => true,
    load: async () => {}
  })
}))

const table = {
  name: 'NDataTable',
  inheritAttrs: false,
  props: ['data', 'pagination', 'rowProps', 'columns'],
  template:
    '<button v-for="row in data" :key="row.id" v-bind="rowProps(row)">{{ row.document_name }}</button>'
}
const row = { id: 'b', project_slug: 'hys', document_name: 'Manual', version: 1 }
const page = (results: unknown[], count = results.length) => ({
  status: 200,
  data: { count, results, next: null, previous: null }
})

async function mountTable(query: Record<string, string>, detail?: Promise<unknown>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ name: 'compdocs', path: '/:project', component: CompDocTable }]
  })
  await router.push({ path: '/hys', query })
  get.mockReset().mockImplementation(async (url: string) => {
    if (url.endsWith('/fields/'))
      return {
        status: 200,
        data: {
          schema_version: 1,
          fields: [{ key: 'document_name', label: 'Name', required: true, read_only: false }]
        }
      }
    if (url.endsWith('/options/')) return page([])
    if (url.endsWith('/a/')) return detail
    return page([row], 9)
  })
  notifyError.mockClear()
  const wrapper = shallowMount(CompDocTable, {
    global: {
      plugins: [router],
      stubs: {
        NDataTable: table,
        NText: true,
        NFlex: true,
        NButton: true,
        NTag: true,
        NAlert: true,
        NSpin: true
      }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

it.each([
  { event: 'dblclick', navigation: false, fails: false },
  { event: 'keydown', navigation: false, fails: true },
  { event: 'dblclick', navigation: true, fails: true },
  { event: 'keydown', navigation: true, fails: false }
])(
  'keeps the $event selection after a pending link (navigation=$navigation, fails=$fails)',
  async ({ event, navigation, fails }) => {
    let finish!: (value: unknown) => void
    const detail = new Promise((resolve) => (finish = resolve))
    const error = vi.fn()
    vi.stubGlobal('$message', { error })
    const { wrapper, router } = await mountTable(navigation ? {} : { document: 'a' }, detail)
    try {
      if (navigation) {
        await router.push({ query: { document: 'a' } })
        await flushPromises()
      }
      expect(get).toHaveBeenCalledWith(expect.stringMatching(/\/a\/$/))
      await wrapper.get('button').trigger(event, { key: 'Enter' })
      const workspace = wrapper.getComponent(CompDocWorkspace)
      expect(workspace.props('document')?.id).toBe('b')
      finish(
        !fails
          ? { status: 200, data: { ...row, id: 'a' } }
          : Promise.reject(new Error('Delayed error'))
      )
      await flushPromises()
      expect(workspace.props('document')?.id).toBe('b')
      expect(error).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  }
)

it('returns the filtered table to the first page after its last row stops matching', async () => {
  const { wrapper, router } = await mountTable({ dashboard_cat: '' })
  try {
    const grid = wrapper.getComponent(table)
    grid.vm.$emit('update:page', 2)
    await flushPromises()
    expect(grid.props('pagination')).toMatchObject({ page: 2, itemCount: 9 })
    const query = get.mock.lastCall?.[1].params
    expect(query).toMatchObject({ page: 2, dashboard_cat: '' })
    const name = grid
      .props('columns')
      .find((column: { key: string }) => column.key === 'document_name')
    await router.push(name.render(row).props.to)
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ document: row.id, dashboard_cat: '' })
    expect(grid.props('pagination')).toMatchObject({ page: 2, itemCount: 9 })
    get
      .mockClear()
      .mockRejectedValueOnce({
        response: { status: 404, data: { code: 'NOT_FOUND', detail: 'Invalid page.' } }
      })
      .mockResolvedValueOnce(page([{ ...row, id: 'first' }], 8))
    wrapper.getComponent(CompDocBulkNumbering).vm.$emit('updated', { ...row, version: 2, cat: 'A' })
    await flushPromises()
    expect(get.mock.calls.map(([, config]) => config.params)).toEqual([
      query,
      { ...query, page: 1 }
    ])
    expect(grid.props('pagination')).toMatchObject({ page: 1, itemCount: 8 })
    expect(grid.props('data')).toMatchObject([{ id: 'first' }])
    expect(notifyError).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

// @vitest-environment jsdom
import { flushPromises, shallowMount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import CompDocTable from '@/features/compliance/pages/CompDocTable.vue'
import CompDocWorkspace from '@/features/compliance/components/CompDocWorkspace.vue'
import CompDocBulkNumbering from '@/features/compliance/components/CompDocBulkNumbering.vue'
import CompDocTableToolbar from '@/features/compliance/components/CompDocTableToolbar.vue'
import DoorsImportPopup from '@/features/compliance/components/DoorsImportPopup.vue'
import UploadPopup from '@/features/compliance/components/UploadPopup.vue'
import type { CompliancePermission } from '@/features/projects/models/projectRegistry'
import { saveBlobAsFile } from '@/shared/services/download'

const project = vi.hoisted(() => ({
  slug: 'hys',
  capabilities: ['certification', 'office', 'doors', 'docproof', 'teamcenter'],
  issue_check_providers: ['docproof'],
  roles: { compliance: 'manager' },
  compliance_permissions: undefined as CompliancePermission[] | undefined
}))
const { get, notifyError } = vi.hoisted(() => ({ get: vi.fn(), notifyError: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: { get }, isAuthenticationFailure: () => false }))
vi.mock('@/shared/services/download', () => ({ saveBlobAsFile: vi.fn() }))
vi.mock('@/shared/services/notify', () => ({ notifyError, notifySuccess: vi.fn() }))
vi.mock('@/features/projects/stores/projectCatalog', () => ({
  useProjectCatalogStore: () => ({
    status: 'ready',
    projects: [
      project,
      { ...project, slug: 'other', capabilities: ['certification'], issue_check_providers: [] }
    ],
    hasFeature: (slug: string, feature: string) =>
      slug === project.slug ? project.capabilities.includes(feature) : feature === 'certification',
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
const row = { id: 'b', project_slug: 'hys', document_name: 'Manual', company: 'Acme', version: 1 }
const page = (results: unknown[], count = results.length) => ({
  status: 200,
  data: { count, results, next: null, previous: null }
})

async function mountTable(
  query: Record<string, string>,
  detail?: Promise<unknown>,
  permissions?: CompliancePermission[]
) {
  project.compliance_permissions = permissions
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
          fields: [
            { key: 'document_name', label: 'Name', required: true, read_only: false },
            {
              key: 'company',
              label: 'Company',
              required: false,
              read_only: false,
              filter_kind: 'text'
            }
          ]
        }
      }
    if (url.endsWith('/numbering-options/'))
      return { data: { provider: 'numarator', configured: true, available: false, formats: [] } }
    if (url.endsWith('/options/')) return page([])
    if (url.endsWith('/a/')) return detail
    if (url.startsWith('projects/other/')) return page([{ ...row, project_slug: 'other' }])
    return page([row], 9)
  })
  notifyError.mockClear()
  const wrapper = shallowMount(CompDocTable, {
    global: {
      plugins: [createPinia(), router],
      stubs: {
        NDataTable: table,
        NCard: { template: '<div><slot /></div>' },
        NDropdown: { name: 'NDropdown', props: ['options'], template: '<n-dropdown-stub />' },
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
  { permissions: ['read'] },
  { permissions: ['read', 'add'] },
  { permissions: ['read', 'edit'] },
  { permissions: ['read', 'delete'] },
  { permissions: ['read', 'integrate'] },
  { permissions: ['read', 'add', 'integrate'] },
  { permissions: ['read', 'edit', 'integrate'] }
] satisfies { permissions: CompliancePermission[] }[])(
  'gates individual document actions for $permissions even with a manager role label',
  async ({ permissions }) => {
    const granted = new Set<CompliancePermission>(permissions)
    const { wrapper } = await mountTable({}, undefined, permissions)
    try {
      const add = granted.has('add')
      const edit = granted.has('edit')
      const integrate = granted.has('integrate')
      const doors = integrate && (add || edit)
      expect(wrapper.getComponent(CompDocTableToolbar).props()).toMatchObject({
        canCreate: add,
        canImport: add,
        issueProviders: integrate ? ['docproof'] : [],
        canImportDoors: doors,
        canOpenAllocations: doors,
        canNumberExisting: integrate && edit
      })
      expect(wrapper.findComponent(DoorsImportPopup).exists()).toBe(doors)
      expect(wrapper.findComponent(UploadPopup).exists()).toBe(add)
      expect(wrapper.findComponent(CompDocBulkNumbering).exists()).toBe(integrate && edit)
      expect(wrapper.getComponent(CompDocWorkspace).props()).toMatchObject({
        canEdit: edit,
        canDelete: granted.has('delete')
      })
      await wrapper.get('button').trigger('contextmenu')
      expect(wrapper.find('n-dropdown-stub').exists()).toBe(true)
      const options = wrapper.getComponent({ name: 'NDropdown' }).props('options')
      expect(options.map(({ key }: { key: string }) => key)).toEqual([
        'open',
        ...(edit ? ['edit'] : []),
        'cover',
        'mail'
      ])
    } finally {
      wrapper.unmount()
    }
  }
)

it('hides Office, DOORS and issue actions on project change while keeping add access', async () => {
  const { wrapper, router } = await mountTable({}, undefined, ['read', 'add', 'integrate'])
  try {
    expect(wrapper.getComponent(CompDocTableToolbar).props()).toMatchObject({
      canImport: true,
      canExportExcel: true,
      canImportDoors: true,
      issueProviders: ['docproof']
    })
    await router.push('/other')
    await flushPromises()
    expect(wrapper.getComponent(CompDocTableToolbar).props()).toMatchObject({
      canCreate: true,
      canImport: false,
      canExportExcel: false,
      canImportDoors: false,
      canExportDoors: false,
      issueProviders: []
    })
    expect(wrapper.findComponent(DoorsImportPopup).exists()).toBe(false)
    expect(wrapper.findComponent(UploadPopup).exists()).toBe(false)
    expect(
      get.mock.calls.some(([url]) => url.includes('other/compliance-documents/exports/doors/'))
    ).toBe(false)
    await wrapper.get('button').trigger('contextmenu')
    const options = wrapper.getComponent({ name: 'NDropdown' }).props('options')
    expect(options.map(({ key }: { key: string }) => key)).toEqual(['open', 'mail'])
  } finally {
    wrapper.unmount()
  }
})

it('hides numbering on project change and ignores the previous project response', async () => {
  const { wrapper, router } = await mountTable({})
  try {
    const canOpenAllocations = () =>
      wrapper.getComponent(CompDocTableToolbar).props('canOpenAllocations')
    expect(canOpenAllocations()).toBe(true)

    const lookup = get.getMockImplementation()!
    const otherOptions = Promise.withResolvers<{ data: { configured: boolean } }>()
    get.mockImplementation((url, config) =>
      url === 'projects/other/compliance-documents/numbering-options/'
        ? otherOptions.promise
        : lookup(url, config)
    )
    await router.push('/other')
    await flushPromises()
    expect(canOpenAllocations()).toBe(false)
    const request = get.mock.calls.find(
      ([url]) => url === 'projects/other/compliance-documents/numbering-options/'
    )
    expect(request?.[1].signal.aborted).toBe(false)

    await router.push('/hys')
    await flushPromises()
    expect(request?.[1].signal.aborted).toBe(true)
    otherOptions.resolve({ data: { configured: false } })
    await flushPromises()
    expect(canOpenAllocations()).toBe(true)
  } finally {
    wrapper.unmount()
  }
})

it('downloads only the selected document cover and cancels pending downloads on exit', async () => {
  const { wrapper } = await mountTable({}, undefined, ['read'])
  const file = new Blob(['cover'])
  vi.mocked(saveBlobAsFile).mockClear()
  await wrapper.get('button').trigger('keydown', { key: 'F10', shiftKey: true })
  get.mockResolvedValueOnce({ data: file })
  wrapper.getComponent({ name: 'NDropdown' }).vm.$emit('select', 'cover')
  await flushPromises()
  expect(get).toHaveBeenLastCalledWith('projects/hys/compliance-documents/b/cover-page/', {
    responseType: 'blob',
    signal: expect.any(AbortSignal)
  })
  expect(saveBlobAsFile).toHaveBeenCalledWith(file, expect.stringMatching(/\.docx$/))
  expect(wrapper.find('n-dropdown-stub').exists()).toBe(false)
  await wrapper.get('button').trigger('contextmenu')
  get.mockResolvedValueOnce({ data: file })
  wrapper.getComponent({ name: 'NDropdown' }).vm.$emit('select', 'cover')
  const signal = get.mock.lastCall?.[1].signal
  wrapper.unmount()
  await flushPromises()
  expect(signal.aborted).toBe(true)
  expect(saveBlobAsFile).toHaveBeenCalledTimes(1)
})

it('keeps the document table and email action unavailable without read permission', async () => {
  const { wrapper } = await mountTable({}, undefined, ['integrate', 'add', 'edit', 'delete'])
  try {
    expect(wrapper.findComponent(table).exists()).toBe(false)
    expect(wrapper.findComponent(CompDocTableToolbar).exists()).toBe(false)
    expect(get).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

it('keeps company labels and filtering tied to the selected document', async () => {
  const { wrapper } = await mountTable({})
  try {
    const grid = wrapper.getComponent(table)
    const company = grid
      .props('columns')
      .find((column: { key: string }) => column.key === 'company')
    expect(company.render(row)).toBe('Acme')
    expect(company.render({ ...row, company: '' })).toBe('—')
    company.renderFilterMenu().props['onUpdate:value']('Acme')
    await flushPromises()
    expect(get.mock.lastCall?.[1].params).toMatchObject({ company: 'Acme', page: 1 })
    expect(wrapper.get('button').attributes('aria-label')).toContain('Manual · Acme')
    await wrapper.get('button').trigger('dblclick')
    expect(wrapper.getComponent(CompDocWorkspace).props('document')).toMatchObject({
      id: 'b',
      company: 'Acme'
    })
  } finally {
    wrapper.unmount()
  }
})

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

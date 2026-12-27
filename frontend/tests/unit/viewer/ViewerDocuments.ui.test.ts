// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { createMemoryHistory, createRouter, type LocationQueryRaw } from 'vue-router'
import ViewerDocuments from '@/viewer/ViewerDocuments.vue'
import type { ViewerDocument } from '@/viewer/api'

// The IDs and filter cases mirror DashboardMembershipSliceTests.
const systems = { id: '21', panel: 'Systems', atas: ['27-00'] }
const controls = { id: '23', panel: 'Controls', atas: ['34-00'] }
const multiPanel: ViewerDocument = {
  id: '00000000-0000-4000-8000-000000000021',
  document_name: 'Multi-panel CAT A',
  document_no: null,
  company: 'Alpha Systems',
  status: 'unknown',
  panel: 'Controls, Systems',
  panel_id: controls.id,
  panel_memberships: [controls, systems],
  unassigned_atas: ['99-00'],
  ata: '27-00, 34-00, 99-00',
  cat: 'A',
  trimmed_cat: 'A',
  risk_level: 'low',
  quality_issues: [],
  delivery_bucket: 'missing_target',
  moc: null,
  document_issue: null,
  cover_page_no: ' CP.+1 ',
  cover_page_issue: null,
  target_date: null,
  revised_target_date: null,
  release_date: null
}
const unassigned: ViewerDocument = {
  ...multiPanel,
  id: '00000000-0000-4000-8000-000000000023',
  document_name: 'Unassigned CAT',
  company: '',
  panel: 'Unassigned',
  panel_id: 'unassigned',
  panel_memberships: [],
  cover_page_no: null,
  unassigned_atas: [],
  ata: '',
  cat: null,
  trimmed_cat: ''
}

const cases: Array<[string, LocationQueryRaw, string[]]> = [
  ['missing CAT', {}, [multiPanel.id, unassigned.id]],
  ['empty CAT', { dashboard_cat: '' }, [unassigned.id]],
  [
    'cover page',
    { dashboard_delivery: 'missing_target', dashboard_cover_page_no: 'CP.+1' },
    [multiPanel.id]
  ],
  ['exact cover page', { dashboard_delivery: 'missing_target', dashboard_cover_page_no: 'CP' }, []],
  [
    'unresolved ATA',
    { dashboard_cat: 'A', dashboard_panel_id: 'unassigned', dashboard_ata: '99-00' },
    [multiPanel.id]
  ],
  [
    'resolved ATA',
    { dashboard_cat: 'A', dashboard_panel_id: 'unassigned', dashboard_ata: '27-00' },
    []
  ],
  ['panel by name', { dashboard_cat: 'A', dashboard_panel: 'Systems' }, [multiPanel.id]],
  ['unmatched panel name within CAT', { dashboard_cat: 'A', dashboard_panel: 'Hydraulics' }, []],
  [
    'name and ATA on the selected panel',
    {
      dashboard_cat: 'A',
      dashboard_panel_id: '23',
      dashboard_panel: 'Controls',
      dashboard_ata: '34-00'
    },
    [multiPanel.id]
  ],
  [
    'name from another panel',
    { dashboard_cat: 'A', dashboard_panel_id: '23', dashboard_panel: 'Systems' },
    []
  ],
  [
    'ATA from another panel',
    {
      dashboard_cat: 'A',
      dashboard_panel_id: '23',
      dashboard_panel: 'Controls',
      dashboard_ata: '27-00'
    },
    []
  ],
  ['unassigned panel name', { dashboard_cat: '', dashboard_panel: 'Unassigned' }, [unassigned.id]],
  [
    'unassigned ID takes precedence over panel name',
    { dashboard_cat: '', dashboard_panel_id: 'unassigned', dashboard_panel: 'Controls' },
    [unassigned.id]
  ],
  ['unassigned ID excludes members', { dashboard_cat: 'A', dashboard_panel_id: 'unassigned' }, []]
]

async function mountDocuments(query: LocationQueryRaw, rows: ViewerDocument[]) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: ViewerDocuments }]
  })
  await router.push({ path: '/', query })
  const table = { name: 'NDataTable', props: ['data'], template: '<div />' }
  const wrapper = mount(ViewerDocuments, {
    props: { project: 'hys', loadDocuments: async () => rows },
    global: {
      plugins: [router],
      stubs: {
        NCard: { template: '<div><slot /></div>' },
        NFlex: { template: '<div><slot /></div>' },
        NAlert: true,
        NButton: true,
        NModal: true,
        NTag: true,
        NText: true,
        NDataTable: table
      }
    }
  })
  await flushPromises()
  const visibleIds = () => {
    const displayed: ViewerDocument[] = wrapper.findComponent(table).props('data')
    return displayed.map(({ id }) => id)
  }
  return { wrapper, visibleIds }
}

it.each(cases)('filters document rows for %s', async (_label, query, expected) => {
  const { wrapper, visibleIds } = await mountDocuments(query, [multiPanel, unassigned])
  try {
    expect(visibleIds()).toEqual(expected)
  } finally {
    wrapper.unmount()
  }
})

it('distinguishes identical names and numbers by company and resets both filters on project change', async () => {
  const first = { ...multiPanel, document_no: 'DOC-1' }
  const second = { ...first, id: '00000000-0000-4000-8000-000000000024', company: 'Beta' }
  const { wrapper, visibleIds } = await mountDocuments({}, [first, second, unassigned])
  try {
    const [search, company] = wrapper.findAll('input')
    await search.setValue('  ALPHA  ')
    expect(visibleIds()).toEqual([first.id])
    await search.setValue('doc-1')
    await company.setValue('  bET  ')
    expect(visibleIds()).toEqual([second.id])
    await company.setValue('')
    expect(visibleIds()).toEqual([first.id, second.id])
    await company.setValue('alpha')
    await wrapper.setProps({ project: 'other' })
    await flushPromises()
    expect(visibleIds()).toEqual([first.id, second.id, unassigned.id])
  } finally {
    wrapper.unmount()
  }
})

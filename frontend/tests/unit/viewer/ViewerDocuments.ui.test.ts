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
  release_date: null,
  next_action_due_date: null
}
const unassigned: ViewerDocument = {
  ...multiPanel,
  id: '00000000-0000-4000-8000-000000000023',
  document_name: 'Unassigned CAT',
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

it.each(cases)('filters document rows for %s', async (_label, query, expected) => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: ViewerDocuments }]
  })
  await router.push({ path: '/', query })
  const table = { name: 'NDataTable', props: ['data'], template: '<div />' }
  const wrapper = mount(ViewerDocuments, {
    props: { project: 'hys', loadDocuments: async () => [multiPanel, unassigned] },
    global: {
      plugins: [router],
      stubs: {
        NCard: { template: '<div><slot /></div>' },
        NFlex: { template: '<div><slot /></div>' },
        NAlert: true,
        NButton: true,
        NInput: true,
        NModal: true,
        NTag: true,
        NText: true,
        NDataTable: table
      }
    }
  })

  try {
    await flushPromises()
    const displayed: ViewerDocument[] = wrapper.findComponent(table).props('data')
    expect(displayed.map(({ id }) => id)).toEqual(expected)
  } finally {
    wrapper.unmount()
  }
})

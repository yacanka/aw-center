// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import ImportPreviewNotices from '@/features/compliance/components/ImportPreviewNotices.vue'

const counts = {
  total_rows: 5,
  created_count: 1,
  updated_count: 1,
  unchanged_count: 0,
  rejected_count: 1
}

it('shows accepted row warnings separately from rejected rows', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
        ...counts,
        warnings: [
          { row: 4, code: 'IMPORT_ATA_UNASSIGNED', fields: { ata: ['27-00'] } },
          {
            row: 4,
            source_rows: [4, 7],
            code: 'IMPORT_SHARED_COVER_NUMBER',
            fields: { cover_page_no: 'CP-15' }
          }
        ],
        warning_count: 2
      }
    }
  })
  expect(wrapper.get('summary').text()).toBe('Import warnings (2)')
  expect(wrapper.text()).toContain('Source rows: 5')
  expect(wrapper.text()).toContain('Documents to create: 1')
  expect(wrapper.text()).toContain('Rejected groups: 1')
  const details = wrapper.get('details')
  details.element.open = true
  await details.trigger('toggle')
  expect(wrapper.get('details').text()).toContain('Row 4')
  expect(wrapper.get('li').text()).toMatch(/accepted.*no panel assignment/i)
  expect(wrapper.get('details').text()).toContain('27-00')
  expect(wrapper.get('details').text()).toContain('Rows 4, 7')
  expect(wrapper.get('details').text()).toContain(
    'This cover page number appears on multiple source rows.'
  )
  expect(wrapper.get('details').text()).toContain('Cover page number: CP-15')
  wrapper.unmount()
})

it('keeps long import notices closed until requested and lists each entry separately', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
        ...counts,
        unmapped_columns: ['Unused 1', 'Unused 2'],
        status_changes: [
          { value: 'new_1', label: 'New status 1' },
          { value: 'new_2', label: 'New status 2' }
        ],
        panel_changes: [{ ata: '29-00', old_name: null, new_name: 'Hydraulics', action: 'create' }]
      }
    }
  })
  expect(wrapper.findAll('li')).toHaveLength(0)
  const headers = wrapper.findAll('.n-collapse-item__header-main')
  expect(headers.map((header) => header.text())).toEqual([
    'There are unmapped columns',
    'New project statuses',
    'Project panel changes'
  ])
  await headers[0].trigger('click')
  await flushPromises()
  expect(wrapper.findAll('li').map((row) => row.text())).toEqual(['Unused 1', 'Unused 2'])
  await headers[1].trigger('click')
  await flushPromises()
  expect(wrapper.findAll('li').map((row) => row.text())).toEqual([
    'Unused 1',
    'Unused 2',
    'New status 1',
    'New status 2'
  ])
  await headers[2].trigger('click')
  await flushPromises()
  expect(wrapper.findAll('li').at(-1)?.text()).toContain('Create 29-00: Hydraulics')
  wrapper.unmount()
})

it('lists different ATA-less panels with an explicit missing ATA label', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
        ...counts,
        panel_changes: [
          { ata: '', old_name: null, new_name: 'Systems', action: 'create' },
          { ata: '', old_name: null, new_name: 'Structures', action: 'create' }
        ]
      }
    }
  })
  await wrapper.find('.n-collapse-item__header-main').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('li').map((row) => row.text())).toEqual([
    'Create ATA not specified: Systems',
    'Create ATA not specified: Structures'
  ])
  wrapper.unmount()
})

it('shows proposed corrections before confirmation, separately from unrelated warnings', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
        ...counts,
        warnings: [
          { row: 2, code: 'IMPORT_ATA_LEADING_ZERO', fields: { ata: ['190 → 0190 (01-90)'] } },
          {
            row: 3,
            code: 'IMPORT_EMPTY_LINES_REMOVED',
            fields: { document_name: [2, 4], document_issue: [2] }
          },
          { row: 4, code: 'IMPORT_ATA_UNASSIGNED', fields: { ata: ['27-00'] } }
        ],
        warning_count: 3
      }
    }
  })
  expect(wrapper.text()).toContain('Proposed corrections (2)')
  expect(wrapper.text()).toContain('Confirm')
  expect(wrapper.get('summary').text()).toBe('Import warnings (1)')
  expect(wrapper.text()).toContain('Row 2')
  expect(wrapper.text()).toContain('190 → 0190 (01-90)')
  expect(wrapper.text()).toContain('Document name: 2, 4')
  expect(wrapper.text()).toContain('Document issue: 2')
  expect(wrapper.text()).not.toContain('IMPORT_')
  wrapper.unmount()
})

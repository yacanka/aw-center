// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import ImportPreviewNotices from './ImportPreviewNotices.vue'

it('shows accepted row warnings separately from rejected rows', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
        warnings: [{ row: 4, code: 'IMPORT_ATA_UNASSIGNED', fields: { ata: ['27-00'] } }],
        warning_count: 1
      }
    }
  })
  expect(wrapper.get('summary').text()).toBe('Accepted row warnings (1)')
  const details = wrapper.get('details')
  details.element.open = true
  await details.trigger('toggle')
  expect(wrapper.get('details').text()).toContain('Row 4')
  expect(wrapper.get('li').text()).toMatch(/accepted.*no panel assignment/i)
  expect(wrapper.get('details').text()).toContain('27-00')
  wrapper.unmount()
})

it('keeps long import notices closed until requested and lists each entry separately', async () => {
  const wrapper = mount(ImportPreviewNotices, {
    props: {
      preview: {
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

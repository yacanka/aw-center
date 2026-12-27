import { expect, it } from 'vitest'
import { tableView } from '@/features/compliance/composables/tablePreferences'
import type { ICompDocFieldMetadata } from '@/features/compliance/models/compdocs'

it('restores only current structured document filters and excludes free text', () => {
  const base: Omit<ICompDocFieldMetadata, 'key' | 'filter_kind'> = {
    label: 'Example',
    type: 'string',
    width: 160,
    sortable: false,
    default_visible: true,
    ellipsis: false,
    choices: [],
    option_source: null
  }
  const fields: ICompDocFieldMetadata[] = [
    { ...base, key: 'document_name', filter_kind: 'text', sortable: true },
    {
      ...base,
      key: 'status',
      filter_kind: 'select',
      choices: [{ value: 'unknown', label: 'Unknown' }]
    },
    { ...base, key: 'panel', filter_kind: 'select', option_source: 'panels' },
    { ...base, key: 'release_date', filter_kind: 'date' }
  ]
  const saved = {
    ordering: '-document_name',
    filters: {
      search: 'private',
      document_name: 'private',
      panel: ['First', 'Removed'],
      status: ['unknown', 'invalid'],
      release_date: { date: '25.12.2026', type: '<=', ignored: 'private' },
      archived: 'true',
      is_archived: false
    }
  }
  expect(tableView(saved, fields, { panels: ['First'] })).toEqual({
    ordering: '-document_name',
    filters: {
      panel: ['First'],
      status: ['unknown'],
      release_date: { date: '25.12.2026', type: '<=' }
    }
  })
  expect(tableView(saved, [], {})).toEqual({ ordering: null, filters: {} })
})

// @vitest-environment jsdom
import { beforeEach, expect, it } from 'vitest'
import { normalizeCompdocFields } from '@/features/compliance/api/compdocContract'
import {
  readCompdocColumnSettings,
  saveCompdocColumnSettings
} from '@/features/compliance/api/compdocColumns'

const fields = normalizeCompdocFields({
  schema_version: 5,
  fields: [
    { key: 'document_name', label: 'Document Name', required: true, read_only: false },
    { key: 'document_no', label: 'Document No', required: false, read_only: false }
  ]
}).fields

beforeEach(() => localStorage.clear())

it('shows the filterable Company column by default without changing saved layouts', () => {
  const { fields: available } = normalizeCompdocFields({
    schema_version: 5,
    fields: [
      { key: 'document_name', label: 'Document Name', required: true, read_only: false },
      {
        key: 'company',
        label: 'Company',
        required: false,
        read_only: false,
        filter_kind: 'text',
        sortable: true
      }
    ]
  })
  const defaults = readCompdocColumnSettings('demo', available, 5)
  expect(defaults[1]).toMatchObject({ key: 'company', filter: true, sorter: true })
  saveCompdocColumnSettings('demo', 5, [defaults[0]])
  expect(readCompdocColumnSettings('demo', available, 5)).toEqual([defaults[0]])
})

it('resets only this project column layout after a schema change', () => {
  saveCompdocColumnSettings('ozgur', 3, [
    { key: 'name', width: 250, sorter: false, filter: false, ellipsis: false }
  ])
  localStorage.setItem('theme', 'dark')
  saveCompdocColumnSettings('other', 4, [])
  expect(readCompdocColumnSettings('ozgur', fields, 5).map((field) => field.key)).toEqual([
    'document_name',
    'document_no'
  ])
  expect(localStorage.getItem('theme')).toBe('dark')
  expect(localStorage.getItem('compdocs>column_settings>other')).not.toBeNull()
})

it('preserves deliberately hidden columns for the current schema', () => {
  saveCompdocColumnSettings('ozgur', 5, [
    { key: 'document_name', width: 250, sorter: false, filter: false, ellipsis: false }
  ])
  expect(readCompdocColumnSettings('ozgur', fields, 5).map((field) => field.key)).toEqual([
    'document_name'
  ])
})

it('migrates visible column order and widths from version 4 to version 5', () => {
  const currentFields = normalizeCompdocFields({
    schema_version: 5,
    fields: [
      { key: 'document_name', label: 'Document Name', required: true, read_only: false },
      { key: 'document_no', label: 'Document No', required: false, read_only: false },
      { key: 'document_issue', label: 'Document Issue', required: false, read_only: false },
      { key: 'cover_page', label: 'Cover Page', required: true, read_only: false }
    ]
  }).fields
  const column = (key: string, width: number) => ({
    key,
    width,
    sorter: false,
    filter: false,
    ellipsis: false
  })
  saveCompdocColumnSettings('ozgur', 4, [
    column('issue', 129),
    column('path', 190),
    column('number', 211),
    column('name', 275),
    column('cover_page_no', 143)
  ])
  saveCompdocColumnSettings('other', 4, [column('number', 150)])

  const migrated = [
    column('document_issue', 129),
    column('document_no', 211),
    column('document_name', 275),
    column('cover_page_no', 143)
  ]
  expect(readCompdocColumnSettings('ozgur', currentFields, 5)).toEqual(migrated)
  expect(localStorage.getItem('compdocs>column_settings>ozgur')).toBe(
    JSON.stringify({ schema_version: 5, project: 'ozgur', settings: migrated })
  )
  expect(localStorage.getItem('compdocs>column_settings>other')).toContain('"schema_version":4')
})

it('groups the number under the name in the recommended register and preserves a standalone number', () => {
  const { fields } = normalizeCompdocFields({
    schema_version: 5,
    fields: [
      'panel',
      'ata',
      'company',
      'cover_page',
      'document_no',
      'document_issue',
      'document_name',
      'target_date',
      'status',
      'release_date'
    ].map((key) => ({ key, label: key, required: false, read_only: false }))
  })
  const layout = readCompdocColumnSettings('register', fields, 5)
  expect(layout.map((column) => column.key)).toEqual([
    'document_name',
    'document_no',
    'panel',
    'ata',
    'document_issue',
    'status',
    'target_date'
  ])
  expect(layout[1].underName).toBe(true)
  saveCompdocColumnSettings('register', 5, layout)
  expect(readCompdocColumnSettings('register', fields, 5)).toEqual(layout)
  saveCompdocColumnSettings('register', 5, [layout[1]])
  expect(readCompdocColumnSettings('register', fields, 5)[0].underName).toBeFalsy()
})

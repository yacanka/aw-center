import { expect, it } from 'vitest'
import { serializeCompdocFilters } from '@/features/compliance/composables/table'

it('serializes name-based Panel and ATA independently while preserving canonical panel ID filters', () => {
  expect(serializeCompdocFilters({ panel: ['Systems'], ata: ['27-00'] })).toEqual({
    panel_name: ['Systems'],
    ata: ['27-00']
  })
  expect(serializeCompdocFilters({ panel: [1, 2], ata: ['27-00'] })).toEqual({
    panel: [1, 2],
    ata: ['27-00']
  })
})

it('serializes separate document identity and cover page filters', () => {
  expect(
    serializeCompdocFilters({
      document_name: 'Flight manual',
      document_no: 'TD-123',
      document_issue: 'B',
      cover_page_no: 'CP-123',
      cover_page_issue: 'A'
    })
  ).toEqual({
    document_name: 'Flight manual',
    document_no: 'TD-123',
    document_issue: 'B',
    cover_page_no: 'CP-123',
    cover_page_issue: 'A'
  })
})

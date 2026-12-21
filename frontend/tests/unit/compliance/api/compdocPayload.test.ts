import { expect, it } from 'vitest'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import {
  buildCompdocCreatePayload,
  buildCompdocUpdatePayload
} from '@/features/compliance/api/compdocPayload'

it('carries a named ATA-less panel when no catalog ID exists yet', () => {
  const document = { ...createEmptyCompdoc(), panel_name: 'Systems' }
  expect(buildCompdocCreatePayload(document)).toMatchObject({
    panel: null,
    panel_name: 'Systems',
    ata: null
  })
  expect(buildCompdocUpdatePayload(document)).toMatchObject({ panel_name: 'Systems' })
})

it('leaves catalog identity authoritative when a panel ID is selected', () => {
  const document = { ...createEmptyCompdoc(), panel: 4, panel_name: 'Systems', ata: '27-00' }
  expect(buildCompdocCreatePayload(document)).not.toHaveProperty('panel_name')
})

it('sends authoritative panel assignments and unassigned ATA codes without scalar projections', () => {
  const document = {
    ...createEmptyCompdoc(),
    panel: 3,
    panel_name: 'Old',
    ata: 'old',
    panel_assignments: [
      { panel: 1, name: 'Systems', ata_chapters: ['27-00', '28-00'] },
      { panel: null, name: 'New', ata_chapters: [] }
    ],
    unassigned_ata_chapters: ['99-00']
  }
  const payload = buildCompdocUpdatePayload(document)
  expect(payload).toMatchObject({
    panel_assignments: document.panel_assignments,
    unassigned_ata_chapters: ['99-00'],
    cover_page: { number: '' }
  })
  expect(payload).not.toHaveProperty('panel')
  expect(payload).not.toHaveProperty('panel_name')
  expect(payload).not.toHaveProperty('ata')
})

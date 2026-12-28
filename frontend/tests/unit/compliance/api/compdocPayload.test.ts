import { expect, it } from 'vitest'
import { createEmptyCompdoc } from '@/features/compliance/api/compdocCatalog'
import { normalizeCompdoc } from '@/features/compliance/api/compdocContract'
import { methodLabel, selectedMethods, setMethods } from '@/features/compliance/models/moc'
import {
  buildCompdocCreatePayload,
  buildCompdocUpdatePayload
} from '@/features/compliance/api/compdocPayload'

it('preserves exact methods, the numbering token and legacy methods without details', () => {
  const document = normalizeCompdoc({ moc: 'M', moc_values: ['4', '6'] })
  expect(methodLabel(document)).toBe('4, 6')
  expect(buildCompdocUpdatePayload(document)).toMatchObject({ moc: 'M', moc_values: ['4', '6'] })
  setMethods(document, ['0'])
  expect(buildCompdocCreatePayload(document)).toMatchObject({ moc: '0', moc_values: ['0'] })
  setMethods(document, null)
  expect(buildCompdocUpdatePayload(document).moc).toBeNull()
  expect(selectedMethods(normalizeCompdoc({ moc: '2' }))).toEqual(['2'])
  const legacy = normalizeCompdoc({ moc: 'M' })
  expect(selectedMethods(legacy)).toEqual(['M'])
  expect(methodLabel(legacy)).toMatch(/^M · /)
  expect(buildCompdocUpdatePayload(legacy)).toMatchObject({ moc: 'M', moc_values: [] })
})

it('round-trips Company without sending its internal key and supports clearing it', () => {
  expect(createEmptyCompdoc().company).toBe('')
  expect(normalizeCompdoc({}).company).toBe('')
  const document = normalizeCompdoc({ company: 'Acme', company_key: 'acme', version: 2 })
  expect(document.company).toBe('Acme')
  const payload = buildCompdocCreatePayload(document)
  expect(payload.company).toBe('Acme')
  expect(payload).not.toHaveProperty('company_key')
  expect(buildCompdocUpdatePayload({ ...document, company: '' }, document)).toMatchObject({
    company: '',
    version: 2
  })
})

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

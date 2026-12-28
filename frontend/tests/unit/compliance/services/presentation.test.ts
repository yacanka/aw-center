import JSZip from 'jszip'
import { describe, expect, it } from 'vitest'
import { buildPresentation } from '@/features/compliance/services/presentation'
import type { PresentationData } from '@/features/compliance/models/compdocDashboard'
import type { PresentationOptions } from '@/features/compliance/models/presentation'
import { dashboardSummary } from '../../../fixtures/compdocDashboard.fixtures'

function sample(): PresentationData {
  const summary = dashboardSummary('demo')
  summary.data_quality.missing_target = 2
  summary.unissued_moc_counts = { 4: 2, 6: 1, M: 1 }
  summary.panel_groups.push({ ...summary.panel_groups[0], id: 'panel:Other', panel: 'Other' })
  return {
    summary,
    overdue: Array.from({ length: 24 }, (_, index) => ({
      document_id: String(index),
      document_no: 'DOC-' + index,
      document_name: 'Test <' + index + '> & Çalışma',
      ata: '27-00',
      panel_ids: ['panel:Systems'],
      target_date: '2026-07-01',
      days: 21
    })),
    assignments: [
      { panel_id: 'panel:Systems', ata: '27', name: 'Example CVE' },
      { panel_id: 'panel:Other', ata: '28', name: 'Outside selection' }
    ],
    can_view_assignments: true
  }
}
const options: PresentationOptions = {
  title: 'Demo & Test',
  language: 'tr',
  panelIds: ['panel:Systems'],
  sections: [
    'summary',
    'distribution',
    'methods',
    'quality',
    'risks',
    'panels',
    'overdue',
    'assignments'
  ]
}

async function unpack(data: PresentationData, opts = options) {
  const file = await buildPresentation(data, opts, new AbortController().signal)
  const zip = await JSZip.loadAsync(await file.arrayBuffer())
  const slides = await Promise.all(
    zip.file(/^ppt\/slides\/slide\d+\.xml$/).map((file) => file.async('string'))
  )
  return { zip, slides, xml: slides.join('\n') }
}

describe('Certification presentation', () => {
  it('generates editable charts and paginated tables from the selected panels', async () => {
    const { zip, xml, slides } = await unpack(sample())
    expect(zip.file(/^ppt\/charts\/chart\d+\.xml$/)).toHaveLength(3)
    expect(xml).toContain('Yönetici özeti')
    expect(xml).toContain('22.07.2026 15:00')
    expect(xml).toContain('Q09')
    expect(xml).toContain('Example CVE')
    expect(xml).not.toContain('Outside selection')
    const tables = slides.filter(
      (s) => s.includes('Geciken belgeler') || s.includes('geciken belgeler')
    )
    expect(tables.length).toBeGreaterThan(1)
    expect(tables.every((s) => s.includes('<a:tbl>') && s.includes('Belge no'))).toBe(true)
    expect(xml.match(/Test &lt;\d+&gt; &amp; Çalışma/g)).toHaveLength(24)
  })
  it('honors section choice, output language and access restrictions', async () => {
    const { slides, xml } = await unpack(
      { ...sample(), can_view_assignments: false },
      { ...options, language: 'en', sections: ['assignments'], panelIds: null }
    )
    expect(slides).toHaveLength(3)
    expect(xml).toContain('Assignments unavailable')
    expect(xml).not.toContain('Example CVE')
    expect(xml).not.toContain('DOC-0')
  })
  it('continues a long ATA list without losing codes or document identity', async () => {
    const data = sample()
    const codes = Array.from({ length: 100 }, (_, i) => '27-' + String(i).padStart(2, '0'))
    data.overdue = [{ ...data.overdue[0], ata: codes.join(', ') }]
    const { slides, xml } = await unpack(data, { ...options, sections: ['overdue'] })
    expect(slides.length).toBeGreaterThan(2)
    expect(slides.slice(1).every((slide) => slide.includes('DOC-0'))).toBe(true)
    expect(xml.match(/27-\d{2}/g)).toHaveLength(100)
  })
  it('aborts a cancelled export before producing a file', async () => {
    const signal = AbortSignal.abort()
    await expect(buildPresentation(sample(), options, signal)).rejects.toMatchObject({
      name: 'AbortError'
    })
  })
})

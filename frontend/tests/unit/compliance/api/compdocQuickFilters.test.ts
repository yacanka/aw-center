import { describe, expect, it } from 'vitest'
import { compdocDashboardFilters } from '@/features/compliance/api/compdocQuickFilters'

describe('dashboard route filters', () => {
  const scope = {
    dashboard_panel: 'Systems',
    dashboard_panel_id: '21',
    dashboard_ata: '27-00'
  }

  it.each([
    {},
    { dashboard_delivery: 'invalid' },
    { dashboard_cat: null },
    { dashboard_risk: ['high'] },
    { dashboard_quality: 'invalid' }
  ])('requires a valid slice before applying scope: %j', (slice) => {
    expect(compdocDashboardFilters({ ...slice, ...scope })).toEqual({})
  })

  it('preserves empty CAT as a slice and keeps all its scope fields', () => {
    expect(compdocDashboardFilters({ dashboard_cat: '', ...scope })).toEqual({
      dashboard_cat: '',
      ...scope
    })
  })

  it('bounds the cover scope and excludes other breakdowns', () => {
    const slice = { dashboard_risk: 'high' }
    expect(
      compdocDashboardFilters({ ...slice, ...scope, dashboard_cover_page_no: ' CP+1 ' })
    ).toEqual({
      ...slice,
      dashboard_cover_page_no: 'CP+1'
    })
    for (const value of ['', '  ', 'x'.repeat(33), ['CP']]) {
      expect(compdocDashboardFilters({ ...slice, dashboard_cover_page_no: value })).toEqual(slice)
    }
  })

  it.each([
    [undefined, { dashboard_panel: 'Systems' }],
    ['021', { dashboard_panel: 'Systems' }],
    ['unassigned', { dashboard_panel: 'Systems', dashboard_panel_id: 'unassigned' }]
  ])('drops ATA without a valid assigned panel ID: %s', (panelId, expectedScope) => {
    expect(
      compdocDashboardFilters({
        ...scope,
        dashboard_panel_id: panelId,
        dashboard_risk: 'high'
      })
    ).toEqual({ dashboard_risk: 'high', ...expectedScope })
  })

  it('accepts delivery, risk and quality slices together', () => {
    const slice = {
      dashboard_delivery: 'issued:authority_review',
      dashboard_risk: 'high',
      dashboard_quality: 'blank_cover_page'
    }
    expect(compdocDashboardFilters({ ...slice, ...scope })).toEqual({ ...slice, ...scope })
  })
})

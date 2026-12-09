import { beforeEach, describe, expect, it, vi } from 'vitest'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/shared/services/notify', () => ({ notifySuccess: vi.fn(), notifyError: vi.fn() }))

import {
  fetchPanels,
  fetchResponsibles,
  updatePanel,
  updateResponsible
} from '@/features/organization/api/organizationProjects'
import { createOrganizationState } from '@/features/organization/composables/organizationState'

describe('organization project API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('writes every chapter and the selected responsible scope', async () => {
    const state = createOrganizationState()
    state.project = 'demo'
    const chapters = [
      { id: 5, ata: '21-00', discipline: 'Cooling' },
      { ata: '24-00', discipline: 'Power' }
    ]
    const panel = { id: 2, name: 'Systems', ata: '21-00', discipline: '', ata_chapters: chapters }
    http.put.mockResolvedValue({ status: 200, data: panel })
    await updatePanel(state, 2, panel)
    expect(http.put.mock.calls[0][1]).toEqual({
      name: 'Systems',
      ata_chapters: [{ ata: '21-00' }, { ata: '24-00' }]
    })
    const assignment = {
      panel: 2,
      person_id: '100001',
      responsibility_role: 'AS',
      ata_chapter: 5,
      name: '',
      email: ''
    }
    http.put.mockResolvedValue({ status: 200, data: assignment })
    await updateResponsible(state, 6, assignment)
    expect(http.put.mock.calls[1][1]).toEqual({
      panel: 2,
      person_id: '100001',
      responsibility_role: 'AS',
      ata_chapter: 5
    })
  })

  it('filters responsible assignments by panel ID when chapters can be empty', async () => {
    http.get.mockResolvedValueOnce({
      status: 200,
      data: { count: 1, next: null, previous: null, results: [{ id: 3, panel: 11 }] }
    })
    const state = createOrganizationState()
    state.project = 'demo'
    await fetchResponsibles(state, '11', 2)
    expect(http.get).toHaveBeenCalledWith('projects/demo/organization/responsible-assignments/', {
      params: { panel_id: '11', page: 2, page_size: 12 }
    })
    expect(state.responsibles).toEqual([{ id: 3, panel: 11 }])
  })

  it('stores panel rows returned across paginated responses', async () => {
    http.get
      .mockResolvedValueOnce({
        status: 200,
        data: {
          count: 2,
          next: '/api/projects/demo/organization/panels/?page=2',
          previous: null,
          results: [{ id: 1, project_slug: 'demo', name: 'Avionics', ata: '23' }]
        }
      })
      .mockResolvedValueOnce({
        status: 200,
        data: {
          count: 2,
          next: null,
          previous: '/api/projects/demo/organization/panels/',
          results: [{ id: 2, project_slug: 'demo', name: 'Electrical', ata: '24' }]
        }
      })
    const state = createOrganizationState()
    state.project = 'demo'

    await fetchPanels(state)

    expect(state.panels).toEqual([
      { id: 1, project_slug: 'demo', project: 'demo', name: 'Avionics', ata: '23' },
      { id: 2, project_slug: 'demo', project: 'demo', name: 'Electrical', ata: '24' }
    ])
    expect(http.get).toHaveBeenNthCalledWith(1, 'projects/demo/organization/panels/', {
      params: { page_size: 200 }
    })
    expect(http.get).toHaveBeenNthCalledWith(2, '/api/projects/demo/organization/panels/?page=2', {
      params: undefined
    })
  })
})

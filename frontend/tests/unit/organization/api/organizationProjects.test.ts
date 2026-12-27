import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import { createOrganizationController } from '@/features/organization/composables/organizationController'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), delete: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/shared/services/notify', () => ({ notifySuccess: vi.fn(), notifyError: vi.fn() }))

import {
  fetchPanels,
  deleteResponsible,
  fetchResponsibles,
  updatePanel,
  updateResponsible
} from '@/features/organization/api/organizationProjects'
import { createOrganizationState } from '@/features/organization/composables/organizationState'
import { updatePerson, deletePerson } from '@/features/organization/api/organizationPeople'

describe('organization project API', () => {
  beforeEach(() => vi.resetAllMocks())

  it('discards pending panels even when the project switches away and back', async () => {
    const scope = effectScope()
    const controller = scope.run(() => createOrganizationController())!
    const response = (id: number) => ({
      status: 200,
      data: { count: 1, next: null, previous: null, results: [{ id, name: 'Demo' }] }
    })
    let finish!: (data: ReturnType<typeof response>) => void
    http.get
      .mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
      .mockResolvedValueOnce(response(2))
    controller.setProject('demo')
    const first = controller.fetchPanels()
    controller.setProject('other')
    expect(controller.loading).toBe(false)
    controller.setProject('demo')
    await controller.fetchPanels()
    finish(response(1))
    await first
    expect(controller.panels.map((panel) => panel.id)).toEqual([2])
    scope.stop()
  })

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

  it('submits versioned project-wide changes and keeps account linking out of ordinary writes', async () => {
    const state = createOrganizationState()
    state.project = 'demo'
    const person = { name: 'Test', email: 'test@example.test', person_id: 'T123', version: 5 }
    http.put.mockResolvedValue({ status: 200, data: person })
    http.delete.mockResolvedValue({ status: 204, data: null })
    await updatePerson(state, 8, { ...person, user_id: 1, username: 'test' })
    expect(http.put).toHaveBeenCalledWith('projects/demo/organization/people/8/', person)
    await updateResponsible(state, 9, {
      ...person,
      version: 2,
      panel: null,
      responsibility_role: 'CVE'
    })
    const endpoint = 'projects/demo/organization/responsible-assignments/9/'
    expect(http.put).toHaveBeenCalledWith(endpoint, {
      version: 2,
      panel: null,
      ata_chapter: null,
      person_id: 'T123',
      responsibility_role: 'CVE'
    })
    await deleteResponsible(state, 9, 3)
    expect(http.delete).toHaveBeenCalledWith(endpoint, { params: { version: 3 } })
    await deletePerson(state, 8, 6)
    expect(http.delete).toHaveBeenCalledWith('projects/demo/organization/people/8/', {
      params: { version: 6 }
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
          next: 'https://example.test/api/projects/demo/organization/panels/?page=2&page_size=200',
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
      params: { page: 1, page_size: 200 }
    })
    expect(http.get).toHaveBeenNthCalledWith(2, 'projects/demo/organization/panels/', {
      params: { page: 2, page_size: 200 }
    })
  })
})

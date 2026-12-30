import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/features/projects/api/projectRegistry', () => ({ fetchProjectRegistry: vi.fn() }))
vi.mock('@/features/projects/api/projectOverview', () => ({ fetchProjectOverview: vi.fn() }))

import { fetchProjectRegistry } from '@/features/projects/api/projectRegistry'
import { fetchProjectOverview } from '@/features/projects/api/projectOverview'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'

const dccProject: ProjectRegistryItem = {
  slug: 'ozgur',
  name: 'Özgür',
  capabilities: ['jira'],
  roles: { compliance: null, organization: null, jira: 'operator' }
}

describe('project catalog authorization state', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('checks features per project while keeping document and organization roles separate', async () => {
    vi.mocked(fetchProjectRegistry).mockResolvedValue([
      {
        ...dccProject,
        capabilities: ['certification', 'office'],
        roles: { compliance: null, organization: 'manager', jira: null }
      },
      {
        ...dccProject,
        slug: 'second',
        capabilities: ['certification'],
        roles: { compliance: 'viewer', organization: null, jira: null }
      }
    ])
    const catalog = useProjectCatalogStore()
    await catalog.load()
    expect(catalog.hasFeature(dccProject.slug, 'office')).toBe(true)
    expect(catalog.hasFeature('second', 'office')).toBe(false)
    expect(catalog.hasFeature('missing', 'office')).toBe(false)
    expect(catalog.hasManagementRole(dccProject.slug, 'organization', 'manager')).toBe(true)
    expect(catalog.hasManagementRole(dccProject.slug, 'compliance', 'viewer')).toBe(false)
    expect(catalog.complianceProjects.map(({ slug }) => slug)).toEqual(['second'])
    catalog.clear()
    expect(catalog.hasFeature(dccProject.slug, 'office')).toBe(false)
  })

  it('keeps all capability decisions closed when catalog loading fails', async () => {
    vi.mocked(fetchProjectRegistry).mockRejectedValue(new Error('offline'))
    const catalog = useProjectCatalogStore()

    await expect(catalog.load()).rejects.toThrow('offline')

    expect(catalog.status).toBe('error')
    expect(catalog.projects).toEqual([])
    expect(catalog.hasAnyRole('jira')).toBe(false)
  })

  it('opens a capability only after a validated server role is ready', async () => {
    vi.mocked(fetchProjectRegistry).mockResolvedValue([dccProject])
    const catalog = useProjectCatalogStore()

    expect(catalog.hasAnyRole('jira')).toBe(false)
    await catalog.load()

    expect(catalog.status).toBe('ready')
    expect(catalog.hasAnyRole('jira')).toBe(true)
  })

  it('accepts new DCC projects without granting unrelated capabilities', async () => {
    vi.mocked(fetchProjectRegistry).mockResolvedValue([
      { ...dccProject, slug: 'hurkus', name: 'Hürkuş' },
      { ...dccProject, slug: 'gokbey_sivil', name: 'Gökbey Sivil' },
      { ...dccProject, slug: 'gokbey_jandarma', name: 'Gökbey Jandarma' }
    ])
    const catalog = useProjectCatalogStore()
    await catalog.load()

    expect(catalog.projects.map((project) => project.slug)).toEqual([
      'hurkus',
      'gokbey_sivil',
      'gokbey_jandarma'
    ])
    expect(catalog.hasAnyRole('jira')).toBe(true)
    expect(catalog.hasAnyRole('compliance')).toBe(false)
    expect(catalog.hasAnyRole('organization')).toBe(false)
  })

  it('publishes refreshed certificate availability even if an earlier catalog read finishes later', async () => {
    let resolveOriginal!: (projects: ProjectRegistryItem[]) => void
    const before = {
      ...dccProject,
      capabilities: ['certification' as const],
      roles: { compliance: 'viewer' as const, jira: null, organization: null }
    }
    vi.mocked(fetchProjectRegistry)
      .mockReturnValueOnce(new Promise((resolve) => (resolveOriginal = resolve)))
      .mockResolvedValueOnce([{ ...before, has_tc_certificate: true }])
    vi.mocked(fetchProjectOverview).mockResolvedValueOnce([])
    const catalog = useProjectCatalogStore()

    const original = catalog.load()
    await catalog.refreshConfiguration()
    resolveOriginal([before])
    await original

    expect(catalog.complianceProjects[0].has_tc_certificate).toBe(true)
  })

  it('does not repopulate account data when an in-flight request resolves after clear', async () => {
    let resolveRequest: (projects: ProjectRegistryItem[]) => void = () => undefined
    vi.mocked(fetchProjectRegistry).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve
      })
    )
    const catalog = useProjectCatalogStore()

    const request = catalog.load()
    catalog.clear()
    resolveRequest([dccProject])
    await request

    expect(catalog.status).toBe('unknown')
    expect(catalog.projects).toEqual([])
    expect(catalog.hasAnyRole('jira')).toBe(false)
  })
})

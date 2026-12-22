import { describe, expect, it } from 'vitest'
import { createMainMenuOptions, type ProjectMenuOption } from '@/app/services/mainMenu'
import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'

const user = { id: 1, is_active: true, is_staff: true }
const project: ProjectRegistryItem = {
  slug: 'ozgur',
  name: 'Özgür',
  capabilities: ['compliance', 'organization', 'jira'],
  roles: { compliance: 'viewer', organization: 'viewer', jira: 'viewer' }
}

describe('project-aware main navigation', () => {
  it('limits Administration and Developer to authorized children', () => {
    const options = createMainMenuOptions([], { id: 2, is_active: true })
    expect(menuKeys(options)).not.toContain('/projects')
    expect(menuKeys(options)).not.toContain('/administration')
    expect(menuKeys(options)).not.toContain('/developer')
    const admin = createMainMenuOptions([], { ...user, is_superuser: true })
    expect(admin.find((o) => o.key === '/administration')?.children?.map((o) => o.key)).toEqual([
      '/projects',
      '/users'
    ])
    expect(admin.find((o) => o.key === '/developer')?.children?.map((o) => o.key)).toEqual([
      '/developer/teamcenter',
      '/developer/doors',
      '/developer/test-data'
    ])
    expect(menuKeys(admin.find((o) => o.key === '/office')!.children!)).toEqual([
      '/compare',
      '/pdf',
      '/pdf/split'
    ])
    expect(menuKeys(admin.find((o) => o.key === '/tools')!.children!)).toEqual([
      '/media-converter',
      '/mermaid',
      '/pptxGallery',
      '/ddfAssistant'
    ])
  })

  it('offers Outlook directly without local workflow entries or project roles', () => {
    const options = createMainMenuOptions([], { id: 2, is_active: true })

    expect(options.find((option) => option.key === '/accelerator/outlook')).toMatchObject({
      label: 'Outlook'
    })
    expect(menuKeys(options)).not.toContain('/accelerator')
    expect(menuKeys(options)).not.toContain('/translator')
  })

  it('offers Mermaid to authenticated users without project roles', () => {
    const options = createMainMenuOptions([], { id: 2, is_active: true })
    expect(
      options.find((o) => o.key === '/tools')?.children?.find((option) => option.key === '/mermaid')
    ).toMatchObject({
      label: 'Mermaid Atölyesi'
    })
    expect(menuKeys(createMainMenuOptions([], {}))).not.toContain('/mermaid')
  })
  it('keeps project domains hidden until the authorized catalog is ready', () => {
    const options = createMainMenuOptions([], user)
    const keys = menuKeys(options)

    expect(keys).not.toContain('/settings')
    expect(keys).not.toContain('/compdocs/home')
    expect(keys).not.toContain('/organization')
    expect(keys).not.toContain('/jira/documents')
    expect(options.find((option) => option.label === 'JIRA')).toMatchObject({ key: '/jira' })
    expect(options.find((option) => option.label === 'JIRA')?.children).toBeUndefined()
    expect(menuKeys(createMainMenuOptions([], {}))).not.toContain('/jira')
  })

  it('shows only domains backed by validated catalog roles', () => {
    const options = createMainMenuOptions([project], user, true)
    const keys = menuKeys(options)

    expect(keys).toContain('/compdocs/home')
    expect(keys).not.toContain('/compdocs/ozgur')
    expect(keys).toContain('/organization')
    expect(keys).toContain('/jira')
    expect(options.find((option) => option.label === 'JIRA')).toMatchObject({ key: '/jira' })
    expect(options.find((option) => option.label === 'JIRA')?.children).toBeUndefined()
  })
})

function menuKeys(options: ProjectMenuOption[]): string[] {
  return options.flatMap((option) => [String(option.key || ''), ...menuKeys(option.children || [])])
}

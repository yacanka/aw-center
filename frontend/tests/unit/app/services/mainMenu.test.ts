import { describe, expect, it } from 'vitest'
import { createMainMenuOptions, type ProjectMenuOption } from '@/app/services/mainMenu'
import { buildNavigationCommands } from '@/app/services/commandSearch'
import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'

const user = { id: 1, is_active: true }
const project: ProjectRegistryItem = {
  slug: 'ozgur',
  name: 'Özgür',
  capabilities: ['certification', 'office', 'doors', 'jira'],
  roles: { compliance: 'viewer', organization: 'viewer', jira: 'viewer' }
}

function flatten(options: ProjectMenuOption[]): ProjectMenuOption[] {
  return options.flatMap((item) => [item, ...flatten(item.children ?? [])])
}

describe('project-aware main navigation', () => {
  it('limits administration, reports and JIRA Documents even with a direct grant', () => {
    const permissions = [
      { codename: 'use_jira_documents', content_type: { app_label: 'integrations' } }
    ]
    const guest = flatten(createMainMenuOptions([], { ...user, permissions })).map(
      (item) => item.key
    )
    for (const key of [
      '/projects',
      '/administration',
      '/developer',
      '/management-reports',
      '/jira?jira_tab=documents'
    ]) {
      expect(guest).not.toContain(key)
    }
    const staff = { ...user, is_staff: true }
    const access = (account: typeof user) =>
      createMainMenuOptions([], account)
        .find((item) => item.key === '/administration')
        ?.children?.map((item) => item.key)
    expect(access(staff)).toEqual(['/management-reports'])
    const editor = { ...staff, permissions }
    expect(access(editor)).toEqual(['/management-reports', '/jira?jira_tab=documents'])
    const admin = { ...user, is_superuser: true }
    expect(access(admin)).toEqual([
      '/management-reports',
      '/jira?jira_tab=documents',
      '/projects',
      '/users',
      '/organization'
    ])
    expect(
      createMainMenuOptions([], admin)
        .find((o) => o.key === '/developer')
        ?.children?.map((o) => o.key)
    ).toEqual(['/developer/teamcenter', '/developer/doors', '/developer/test-data'])
  })

  it('separates the contacts directory, role administration and dashboard-only sessions', () => {
    const permissions = [{ codename: 'manage_project_roles', content_type: { app_label: 'orgs' } }]
    const keys = (account: Parameters<typeof createMainMenuOptions>[1], organization = false) =>
      flatten(createMainMenuOptions([], account, organization)).map((item) => item.key)
    expect(keys(user)).toContain('/contacts')
    expect(keys({ ...user, permissions })).not.toContain('/organization')
    expect(keys(user, true)).toContain('/organization')
    expect(keys({ ...user, is_staff: true, permissions })).toContain('/organization')
    const restricted = keys({ ...user, is_superuser: true, dashboard_only: true }, true)
    expect(restricted).not.toContain('/contacts')
    expect(restricted).not.toContain('/organization')
  })

  it('offers direct tools without a project role and prevents launching the disabled agent', () => {
    const menu = createMainMenuOptions([], user)
    const entries = flatten(menu)
    const keys = entries.map((item) => item.key)
    for (const key of [
      '/accelerator/outlook',
      '/task/ecr',
      '/mermaid',
      '/compare',
      '/pdf/split',
      '/media-converter',
      '/pptxGallery',
      '/teamcenter',
      '/integrations'
    ])
      expect(keys).toContain(key)
    for (const key of [
      '/accelerator',
      '/translator',
      '/settings',
      '/compdocs/home',
      '/compdocs/coverpagecreator',
      '/organization',
      '/ddfAssistant'
    ])
      expect(keys).not.toContain(key)
    expect(entries.find((item) => item.key === '/jira')?.children?.map((item) => item.key)).toEqual(
      [
        '/jira?jira_tab=watcher',
        '/jira?jira_tab=subtask',
        '/jira?jira_tab=minutes',
        '/jira?jira_tab=jira'
      ]
    )
    expect(entries.find((item) => item.key === '/doors/agent')).toMatchObject({
      label: 'DOORS Agent',
      disabled: true
    })
    expect(buildNavigationCommands(menu).some((c) => c.path === '/doors/agent')).toBe(false)
    expect(buildNavigationCommands(createMainMenuOptions([], {}))).toEqual([])
  })

  it('keeps cover rules reachable for a superuser before the first project exists', () => {
    const admin = { ...user, is_superuser: true }
    const tool = '/compdocs/coverpagecreator'
    expect(flatten(createMainMenuOptions([], admin)).map((item) => item.key)).toContain(tool)
    const restricted = createMainMenuOptions([], { ...admin, dashboard_only: true })
    expect(flatten(restricted).map((item) => item.key)).not.toContain(tool)
  })

  it('uses catalog access for the dashboard, documents, cover pages and organization', () => {
    const options = createMainMenuOptions([project], { ...user, is_superuser: true }, true)
    const keys = flatten(options).map((o) => o.key)
    expect(keys).toContain('/compdocs/home')
    expect(keys).toContain('/compdocs/home?view=documents')
    expect(keys).toContain('/compdocs/coverpagecreator')
    expect(keys).not.toContain('/compdocs/ozgur')
    expect(keys).toContain('/organization')
    expect(keys).toContain('/ddfAssistant')
    for (const entry of flatten(options).filter(
      (item) => item.type !== 'group' && item.type !== 'divider'
    )) {
      expect(entry.hint).toBeTruthy()
      expect(String(entry.label).length).toBeLessThanOrEqual(18)
    }
  })
})

import { describe, expect, it, vi } from 'vitest'

vi.mock('@/shared/api/http', () => ({ apiClient: { get: vi.fn() } }))

import { parseProjectRegistryItems } from '@/features/projects/api/projectRegistry'
import { hasProjectManagementRole } from '@/features/projects/models/projectRegistry'

const project = {
  slug: 'ozgur',
  name: 'Özgür',
  capabilities: ['certification'],
  roles: { compliance: 'editor', organization: 'viewer', jira: null }
}

describe('project registry fail-closed parsing', () => {
  it('accepts numbering without granting certification access', () => {
    const numbering = {
      ...project,
      capabilities: ['numarator'],
      roles: { compliance: null, organization: null, jira: null }
    }
    expect(parseProjectRegistryItems([numbering], 'compliance')).toEqual([])
    expect(() => parseProjectRegistryItems([{ ...numbering, roles: project.roles }])).toThrow(
      /invalid item/
    )
    const both = { ...project, capabilities: ['certification', 'numarator'] }
    expect(parseProjectRegistryItems([both], 'compliance')).toEqual([both])
  })

  it('accepts empty selections and keeps role domains independent of features', () => {
    const blank = {
      ...project,
      capabilities: [],
      roles: { compliance: null, organization: null, jira: null }
    }
    const org = {
      ...project,
      capabilities: ['certification', 'office'],
      roles: { ...project.roles, compliance: null }
    }
    expect(parseProjectRegistryItems([blank, org])).toEqual([org])
    expect(parseProjectRegistryItems([org], 'compliance')).toEqual([])
    expect(parseProjectRegistryItems([org], 'organization')).toEqual([org])
    expect(() => parseProjectRegistryItems([{ ...blank, capabilities: ['organization'] }])).toThrow(
      /invalid item/
    )
    expect(() => parseProjectRegistryItems([{ ...blank, capabilities: ['compliance'] }])).toThrow(
      /invalid item/
    )
    expect(() =>
      parseProjectRegistryItems([{ ...project, capabilities: ['certification', 'certification'] }])
    ).toThrow(/invalid item/)
  })

  it('accepts only enabled providers in the authorized subset', () => {
    const docproof = {
      ...project,
      capabilities: ['certification', 'docproof'],
      issue_check_providers: ['docproof']
    }
    expect(parseProjectRegistryItems([docproof])).toEqual([docproof])
    for (const providers of [['teamcenter'], ['docproof', 'docproof'], ['office']]) {
      expect(() =>
        parseProjectRegistryItems([{ ...docproof, issue_check_providers: providers }])
      ).toThrow(/invalid item/)
    }
  })

  it('honors the database limits and refuses unsupported selection shapes', () => {
    const item = { ...project, slug: 'x'.repeat(50), name: 'Ş'.repeat(255) }
    expect(parseProjectRegistryItems([item])).toEqual([item])
    for (const invalid of [
      { ...item, slug: 'x'.repeat(51) },
      { ...item, name: 'x'.repeat(256) },
      { ...item, selection: { order: 0, label: 'Label', group: null, artwork: {} } }
    ]) {
      expect(() => parseProjectRegistryItems([invalid])).toThrow(/invalid item/)
    }
  })

  it.each(['gokbey_jandarma', 'gokbey_sivil', 'project-variant'])(
    'accepts catalog slug %s without losing other projects',
    (slug) => {
      const projects = [project, { ...project, slug }]
      expect(parseProjectRegistryItems(projects)).toEqual(projects)
    }
  )

  it.each(['../ozgur', 'ozgur/other', 'ozgur?admin=true', 'ozgur#other', 'ozgur other'])(
    'rejects unsafe slug %s',
    (slug) => {
      expect(() => parseProjectRegistryItems([{ ...project, slug }])).toThrow(/invalid item/)
    }
  )

  it('rejects roles for unsupported capabilities', () => {
    expect(() => parseProjectRegistryItems([{ ...project, capabilities: ['jira'] }])).toThrow(
      /invalid item/
    )
  })

  it('accepts a valid empty catalog without synthesizing projects', () => {
    expect(parseProjectRegistryItems([], 'compliance')).toEqual([])
  })

  it('filters capability-less projects', () => {
    expect(
      parseProjectRegistryItems(
        [
          project,
          {
            ...project,
            slug: 'jira',
            capabilities: ['jira'],
            roles: { compliance: null, organization: null, jira: 'viewer' }
          }
        ],
        'compliance'
      )
    ).toEqual([project])
  })

  it('filters projects for which the server granted no role', () => {
    expect(
      parseProjectRegistryItems(
        [{ ...project, roles: { ...project.roles, compliance: null } }],
        'compliance'
      )
    ).toEqual([])
  })

  it('rejects malformed responses instead of granting fallback capabilities', () => {
    expect(() => parseProjectRegistryItems({ results: [project] }, 'compliance')).toThrow(/invalid/)
    expect(() => parseProjectRegistryItems([{ ...project, roles: {} }], 'compliance')).toThrow(
      /invalid item/
    )
  })

  it('compares only roles in the management hierarchy', () => {
    expect(hasProjectManagementRole('manager', 'editor')).toBe(true)
    expect(hasProjectManagementRole('viewer', 'editor')).toBe(false)
    expect(hasProjectManagementRole('publisher', 'viewer')).toBe(false)
  })
})

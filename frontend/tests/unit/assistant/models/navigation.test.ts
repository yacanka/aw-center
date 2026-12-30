import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { routes } from '@/app/router/routes'
import { createMainMenuOptions, type ProjectMenuOption } from '@/app/services/mainMenu'
import { resolveAssistantPath } from '@/features/assistant/models/navigation'

const router = createRouter({ history: createMemoryHistory('/app/'), routes })
const guideRows = JSON.parse(
  readFileSync(
    new URL('../../../../../backend/integrations/assistant/guide_data.json', import.meta.url),
    'utf8'
  )
) as { id: string; path: string }[]

function leaves(options: ProjectMenuOption[]): string[] {
  return options.flatMap((item) =>
    item.children
      ? leaves(item.children)
      : item.type === 'divider'
        ? []
        : [String(item.key).split('?')[0]]
  )
}

describe('assistant canonical navigation', () => {
  it('covers the effective menu and the tools linked from Certification Dashboard', () => {
    const menu = leaves(
      createMainMenuOptions(
        [
          {
            slug: 'aesa',
            name: 'AESA',
            capabilities: ['certification', 'office', 'doors', 'jira'],
            roles: { compliance: 'viewer', jira: 'viewer', organization: 'viewer' }
          }
        ],
        { id: 1, is_superuser: true },
        true
      )
    )
    const expected = [...new Set(menu)].sort()
    expect(guideRows.map((entry) => entry.path).sort()).toEqual(expected)
    expect(new Set(guideRows.map((entry) => entry.id)).size).toBe(guideRows.length)
    for (const entry of guideRows) {
      expect(resolveAssistantPath(entry.path, router)).toBe(
        entry.path === '/doors/agent' ? null : entry.path
      )
    }
  })

  it('removes the document analyzer and translation entry points', () => {
    expect(router.hasRoute('docAnalyzer')).toBe(false)
    expect(router.hasRoute('workflowAccelerator')).toBe(false)
    for (const path of [
      '/accelerator',
      '/accelerator/translator',
      '/translator',
      '/compdocs/docAnalyzer'
    ]) {
      expect(router.resolve(path).name).toBe('NotFound')
      expect(resolveAssistantPath(path, router)).toBeNull()
    }
  })

  it.each([
    ['/compdocs/home', 'compdocsHome'],
    ['/compdocs/settings', 'compdocsSettings'],
    ['/compdocs/coverpagecreator', 'coverpagecreator']
  ])('keeps %s distinct from a project slug', (path, name) => {
    expect(router.resolve(path).name).toBe(name)
  })

  it('accepts a canonical dynamic project path', () => {
    expect(resolveAssistantPath('/compdocs/aesa', router)).toBe('/compdocs/aesa')
    expect(router.resolve('/compdocs/hurkus_2_tc').name).toBe('compdocs')
  })

  it.each([
    '//host/path',
    'https://host/compare',
    '/compare?token=x',
    '/compare#x',
    '/compare\\x',
    '/compare/excel',
    '/outlook',
    '/welcome',
    '/',
    '/missing',
    '/app/compare',
    '/compare/',
    '/%63ompare',
    '/compdocs/../compare',
    '/compdocs/aesa?x=y',
    '/compdocs//aesa',
    '/compare\n'
  ])('rejects unsafe or noncanonical path %s', (path) => {
    expect(resolveAssistantPath(path, router)).toBeNull()
  })
})

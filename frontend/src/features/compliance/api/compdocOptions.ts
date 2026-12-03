import { apiClient } from '@/shared/api/http'
import { compdocCollectionPath } from '@/shared/api/apiPaths'
import { getPaginatedResults, getPaginationMeta } from '@/shared/services/pagination'

export type CompdocOptionKind = 'panel' | 'user' | 'group'

export interface CompdocAtaOption {
  label: string
  value: string
}

export interface CompdocReferenceOption {
  id: number
  label: string
  name?: string
  username?: string
  ata?: string
  ata_chapters?: { id: number; ata: string; discipline: string }[]
}

export interface CompdocPanelReference extends CompdocReferenceOption {
  name: string
}

export function panelChapters(panel: CompdocPanelReference): string[] {
  return panel.ata_chapters?.map((chapter) => chapter.ata) ?? (panel.ata ? [panel.ata] : [])
}

/** Load all bounded project-scoped selector values from the compliance API. */
export function fetchCompdocOptions(project: string, kind: 'ata'): Promise<CompdocAtaOption[]>
export function fetchCompdocOptions(
  project: string,
  kind: CompdocOptionKind
): Promise<CompdocReferenceOption[]>
export async function fetchCompdocOptions(
  project: string,
  kind: CompdocOptionKind | 'ata'
): Promise<Array<CompdocReferenceOption | CompdocAtaOption>> {
  const path = `${compdocCollectionPath(project)}options/`
  const results: Array<CompdocReferenceOption | CompdocAtaOption> = []
  let page = 1

  while (true) {
    const response = await apiClient.get<unknown>(path, {
      params: { kind, page, page_size: 200 }
    })
    const current = getPaginatedResults<CompdocReferenceOption | CompdocAtaOption>(response.data)
    const pagination = getPaginationMeta(response.data)
    if (!pagination) throw new Error('The compliance option response is invalid.')
    results.push(...current)
    if (!pagination.next || results.length >= pagination.count || !current.length) return results
    page += 1
  }
}

export function isCompdocPanelReference(
  option: CompdocReferenceOption
): option is CompdocPanelReference {
  return (
    typeof option.name === 'string' &&
    (Array.isArray(option.ata_chapters) || typeof option.ata === 'string')
  )
}

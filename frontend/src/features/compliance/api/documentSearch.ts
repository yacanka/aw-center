import { apiClient } from '@/shared/api/http'
import { compdocCollectionPath } from '@/shared/api/apiPaths'
import type { ICompDoc } from '@/features/compliance/models/compdocs'

export async function searchProjectDocuments(project: string, search: string, signal: AbortSignal) {
  const { data } = await apiClient.get<{ results: ICompDoc[] }>(compdocCollectionPath(project), {
    params: { search, page_size: 6 },
    signal
  })
  return data.results
}

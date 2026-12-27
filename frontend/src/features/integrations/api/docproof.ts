import { apiClient } from '@/shared/api/http'
import { API_PATHS } from '@/shared/api/apiPaths'

/** Return the current DocProof issue for one document identifier. */
export async function searchDocproof(
  documentNumber: string,
  signal?: AbortSignal,
  project?: string
): Promise<number> {
  const response = await apiClient.get<number>(`${API_PATHS.docproof}/search/`, {
    params: { document_no: documentNumber, ...(project ? { project_slug: project } : {}) },
    signal
  })
  if (!Number.isSafeInteger(response.data)) throw new Error('Invalid DocProof issue')
  return response.data
}

import { apiClient } from '@/shared/api/http'
import { compdocCollectionPath } from '@/shared/api/apiPaths'

/** Export the complete current compliance-document register for one project. */
export async function exportCompdocWorkbook(project: string, signal?: AbortSignal): Promise<Blob> {
  return (
    await apiClient.get<Blob>(`${compdocCollectionPath(project)}export/`, {
      signal,
      responseType: 'blob'
    })
  ).data
}

export async function downloadArtwork(project: string, signal: AbortSignal): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(
    'projects/items/' + encodeURIComponent(project) + '/artwork/',
    { signal, responseType: 'blob' }
  )
  return data
}

export async function downloadTcCertificate(project: string, signal: AbortSignal): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(
    `${compdocCollectionPath(project)}dashboard/tc-certificate/`,
    {
      responseType: 'blob',
      signal
    }
  )
  return data
}

/** Download the anonymized analytics for the projects readable by the current session. */
export async function exportDashboardJson(): Promise<Blob> {
  const { data } = await apiClient.get<unknown>('compliance/dashboard/export/')
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    throw new Error('Dashboard JSON dosyası alınamadı.')
  }
  return new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' })
}

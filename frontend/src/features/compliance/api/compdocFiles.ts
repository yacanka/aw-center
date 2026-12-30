import { apiClient } from '@/shared/api/http'
import { compdocCollectionPath, compdocDocumentPath } from '@/shared/api/apiPaths'

export async function downloadCoverPage(project: string, id: string, signal: AbortSignal) {
  const { data } = await apiClient.get<Blob>(`${compdocDocumentPath(project, id)}/cover-page/`, {
    signal,
    responseType: 'blob'
  })
  return data
}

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

/** Download the anonymized analytics for one authorized project. */
export async function exportDashboardJson(project: string): Promise<Blob> {
  const { data } = await apiClient.get<unknown>('compliance/dashboard/export/', {
    params: { project }
  })
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    throw new Error('Dashboard JSON dosyası alınamadı.')
  }
  return new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' })
}

/** Internal snapshot with real labels and artwork for every readable Certification project. */
export async function exportWebDashboardJson(): Promise<Blob> {
  const { data } = await apiClient.get<Blob>('compliance/dashboard/web-export/', {
    responseType: 'blob',
    // This request aggregates every accessible project's full timeline and images.
    timeout: 120_000
  })
  if (!(data instanceof Blob) || !data.size || !data.type.startsWith('application/json')) {
    throw new Error('Web Dashboard JSON dosyası alınamadı.')
  }
  return data
}

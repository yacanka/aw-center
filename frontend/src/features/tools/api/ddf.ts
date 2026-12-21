import { API_PATHS } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'
import { isPaginatedResponse, type PaginationQuery } from '@/shared/services/pagination'
import type { DdfChanges, DdfDraft, IDdf } from '@/features/tools/models/ddf'

const collection = `${API_PATHS.ddf}/`

export async function fetchDdfPage(params: PaginationQuery) {
  const { data } = await apiClient.get<unknown>(collection, { params })
  if (!isPaginatedResponse<IDdf>(data)) throw new Error('Invalid DDF page.')
  return data
}

export async function createDdf(draft: DdfDraft) {
  return (await apiClient.post<IDdf>(collection, draft)).data
}

export async function uploadDdf(body: FormData) {
  return (await apiClient.post<IDdf>(`${collection}upload/`, body)).data
}

export async function updateDdf(id: number, changes: DdfChanges) {
  return (await apiClient.patch<IDdf>(`${collection}${id}/`, changes)).data
}

export async function deleteDdf(id: number) {
  await apiClient.delete<void>(`${collection}${id}/`)
}

export async function deleteDdfs() {
  return (await apiClient.delete<{ message: string }>(collection)).data
}

export async function assessDdf({ id, comments }: IDdf) {
  return (await apiClient.post<string[]>(`${collection}assessment/`, { id, comments })).data
}

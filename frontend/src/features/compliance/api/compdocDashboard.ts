import { apiClient as axios } from '@/shared/api/http'
import type {
  CompDocDashboardSummary,
  DashboardRiskLoader
} from '@/features/compliance/models/compdocDashboard'
import { compdocCollectionPath } from '@/shared/api/apiPaths'

import { parseCompdocDashboard, parseDashboardRiskPage } from '../models/parseCompdocDashboard'

export { parseCompdocDashboard }

/** Fetch complete project analytics without depending on paginated table rows. */
export async function fetchCompdocDashboard(
  projectSlug: string,
  signal?: AbortSignal
): Promise<CompDocDashboardSummary> {
  const response = await axios.get<unknown>(`${compdocCollectionPath(projectSlug)}dashboard/`, {
    signal
  })
  return parseCompdocDashboard(response.data)
}

export const fetchDashboardRisks: DashboardRiskLoader = async (project, params, signal) => {
  const response = await axios.get<unknown>(`${compdocCollectionPath(project)}dashboard/risks/`, {
    params,
    signal
  })
  return parseDashboardRiskPage(response.data)
}

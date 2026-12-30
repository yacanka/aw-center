import { apiClient as axios } from '@/shared/api/http'
import type {
  CertificationTargets,
  CompDocDashboardSummary,
  DashboardRiskLoader,
  PresentationLoader
} from '@/features/compliance/models/compdocDashboard'
import { compdocCollectionPath } from '@/shared/api/apiPaths'

import {
  isCertificationTargets,
  parseCompdocDashboard,
  parseDashboardRiskPage,
  parsePresentation
} from '../models/parseCompdocDashboard'

export { parseCompdocDashboard }

const targetsPath = (slug: string) => `${compdocCollectionPath(slug)}certification-targets/`

export async function readCertificationTargets(slug: string, signal: AbortSignal) {
  const { data } = await axios.get<unknown>(targetsPath(slug), { signal })
  if (!isCertificationTargets(data)) throw new Error('Geçersiz sertifikasyon tarihleri.')
  return data
}

export async function saveCertificationTargets(slug: string, targets: CertificationTargets) {
  const { data } = await axios.put<unknown>(targetsPath(slug), targets)
  if (!isCertificationTargets(data)) throw new Error('Geçersiz sertifikasyon tarihleri.')
  return data
}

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

export const fetchPresentation: PresentationLoader = async (project, signal) => {
  const { data } = await axios.get<unknown>(
    `${compdocCollectionPath(project)}dashboard/presentation/`,
    { signal }
  )
  return parsePresentation(data, project)
}

export const fetchDashboardRisks: DashboardRiskLoader = async (project, params, signal) => {
  const response = await axios.get<unknown>(`${compdocCollectionPath(project)}dashboard/risks/`, {
    params,
    signal
  })
  return parseDashboardRiskPage(response.data)
}

import { apiClient as axios } from '@/shared/api/http'
import { readWithRetry } from '@/shared/api/readWithRetry'
import type { PersonalConnectionCapability } from './personalConnection'

export type IntegrationStatus = 'ready' | 'attention'
export type IntegrationHealthStatus =
  'available' | 'degraded' | 'unavailable' | 'not_configured' | 'unsupported' | 'checking'

export type IntegrationHealth = {
  status: IntegrationHealthStatus
  detail: string
  stage?: string
  checked_at: string | null
  latency_ms: number | null
  source: 'live' | 'cache' | 'circuit' | 'busy'
}

export type IntegrationItem = {
  id: string
  name: string
  category: 'external' | 'local'
  status: IntegrationStatus
  configured: boolean
  description: string
  details?: string
  capabilities: string[]
  route: string | null
  platform: 'windows' | 'cross-platform'
  health?: IntegrationHealth
  connection?: PersonalConnectionCapability
}

/** Returns the non-secret integration capability and readiness catalog. */
export async function fetchIntegrationCatalog(
  probe = false,
  refresh = false,
  signal?: AbortSignal,
  onRetry?: () => void
) {
  const read = (scope?: AbortSignal) =>
    axios.get<{ integrations: IntegrationItem[] }>('integrations/', {
      signal: scope,
      params: { probe: probe || undefined, refresh: refresh || undefined }
    })
  // A live probe can contact the provider. Only repeat the cached catalog read.
  const response = await (probe || refresh ? read(signal) : readWithRetry(read, signal, onRetry))
  return response.data.integrations
}

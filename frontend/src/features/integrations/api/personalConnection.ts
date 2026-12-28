import { isAxiosError } from 'axios'
import { readWithRetry } from '@/shared/api/readWithRetry'
import { apiClient } from '@/shared/api/http'

export type PersonalProvider = 'teamcenter' | 'ai-chat' | 'numarator' | 'docproof'
export type ConnectionState = 'connected' | 'disconnected' | 'checking'

export interface PersonalConnectionStatus {
  state: ConnectionState
  version: number
  name?: string
}

export interface PersonalConnectionCapability extends PersonalConnectionStatus {
  mode: 'personal'
  can_connect: boolean
}

export interface PersonalConnectionDetails extends PersonalConnectionStatus {
  configured: boolean
  can_connect: boolean
}

export interface OpenAllocationsWarning {
  count: number
  version: number
}

export function isPersonalProvider(value: string): value is PersonalProvider {
  return (
    value === 'teamcenter' || value === 'ai-chat' || value === 'numarator' || value === 'docproof'
  )
}

function connectionPath(provider: PersonalProvider): string {
  return `integrations/${provider}/connection/`
}

export async function fetchPersonalConnection(provider: PersonalProvider, signal: AbortSignal) {
  const response = await readWithRetry(
    (scope) =>
      apiClient.get<PersonalConnectionDetails>(connectionPath(provider), { signal: scope }),
    signal
  )
  return response.data
}

export interface TeamcenterCookies {
  jsessionid: string
  xsrf_token: string
  _csrf?: string
}

export async function connectTeamcenter(cookies: TeamcenterCookies) {
  const response = await apiClient.post<PersonalConnectionStatus>(
    connectionPath('teamcenter'),
    cookies,
    { timeout: 30_000 }
  )
  return response.data
}

export async function connectPersonalProvider(
  provider: Exclude<PersonalProvider, 'teamcenter'>,
  credential: string
) {
  const response = await apiClient.post<PersonalConnectionStatus>(
    connectionPath(provider),
    provider === 'docproof' ? { jsessionid: credential } : { token: credential },
    { timeout: 30_000 }
  )
  return response.data
}

export async function disconnectPersonalProvider(
  provider: PersonalProvider,
  version: number,
  confirmOpenAllocations: boolean
) {
  await apiClient.delete(connectionPath(provider), {
    data: { confirm_open_allocations: confirmOpenAllocations, connection_version: version }
  })
}

export function getOpenAllocationsWarning(cause: unknown): OpenAllocationsWarning | null {
  if (!isAxiosError(cause) || cause.response?.status !== 409) return null
  const payload = cause.response.data
  if (
    payload?.code !== 'NUMARATOR_OPEN_ALLOCATIONS' ||
    !Number.isSafeInteger(payload.open_allocations) ||
    payload.open_allocations < 1 ||
    !Number.isSafeInteger(payload.connection_version) ||
    payload.connection_version < 0
  ) {
    return null
  }
  return { count: payload.open_allocations, version: payload.connection_version }
}

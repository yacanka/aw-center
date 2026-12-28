import { apiClient } from '@/shared/api/http'

export interface JobChange {
  event_id: number
  job_id: string
  status: 'failed' | 'reconciliation_required'
  code: string
}

interface JobChanges {
  account: number
  baseline?: number
  items: JobChange[]
  cursor: number
  more: boolean
}

export async function fetchJobChanges(
  params: { after: number } | { elapsed_ms: number },
  signal: AbortSignal
) {
  const { data } = await apiClient.get<JobChanges>('attention/jobs/changes/', {
    params,
    signal
  })
  const after = 'after' in params ? params.after : data?.baseline
  if (
    !data ||
    after === undefined ||
    !Number.isSafeInteger(after) ||
    after < 0 ||
    !Number.isSafeInteger(data.cursor) ||
    data.cursor < after ||
    !Number.isSafeInteger(data.account) ||
    typeof data.more !== 'boolean' ||
    !Array.isArray(data.items) ||
    data.items.length > 50 ||
    data.items.some(
      (item) =>
        !item ||
        !Number.isSafeInteger(item.event_id) ||
        item.event_id <= after ||
        item.event_id > data.cursor ||
        typeof item.job_id !== 'string' ||
        !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(item.job_id) ||
        !['failed', 'reconciliation_required'].includes(item.status) ||
        typeof item.code !== 'string' ||
        !/^[A-Z][A-Z0-9_]{0,63}$/.test(item.code)
    )
  ) {
    throw new Error('Invalid job change response.')
  }
  return data
}

import { describe, expect, it, vi } from 'vitest'
const http = vi.hoisted(() => ({ post: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
import {
  createWordTranslationJob,
  isActiveJobStatus,
  isFailedJobStatus
} from '@/features/jobs/api/jobs'

describe('job terminal-state policy', () => {
  it('treats reconciliation-required as terminal failure', () => {
    expect(isActiveJobStatus('reconciliation_required')).toBe(false)
    expect(isFailedJobStatus('reconciliation_required')).toBe(true)
  })
})

it('replays a lost upload response and starts a new attempt after success', async () => {
  const file = new File(['word'], 'report.docx')
  http.post.mockRejectedValueOnce(new Error('Network')).mockResolvedValue({ data: {} })
  await expect(createWordTranslationJob(file, 'tr2en')).rejects.toThrow('Network')
  await createWordTranslationJob(file, 'tr2en')
  await createWordTranslationJob(file, 'tr2en')
  const keys = http.post.mock.calls.map((call) => call[2].headers['Idempotency-Key'])
  expect(keys[1]).toBe(keys[0])
  expect(keys[2]).not.toBe(keys[0])
})

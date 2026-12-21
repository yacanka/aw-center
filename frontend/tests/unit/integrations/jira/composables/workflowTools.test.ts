import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope, ref } from 'vue'
import { useWorkflowList } from '@/features/integrations/jira/composables/workflows/useWorkflowList'
import { useWorkflowDetail } from '@/features/integrations/jira/composables/workflows/useWorkflowDetail'
import { useWorkflowActionKeys } from '@/features/integrations/jira/composables/workflows/useWorkflowActionKeys'

function pending<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

afterEach(() => vi.useRealTimers())

describe('workflow tools with a non-ECR record', () => {
  it('keeps independent keys per workflow, version, action and screen', () => {
    const { idempotencyKeyFor: key } = useWorkflowActionKeys<'start' | 'retry'>()
    const first = { id: 'sample', version: 1 }
    const original = key(first, 'start')
    expect(key({ ...first }, 'start')).toBe(original)
    expect(key(first, 'retry')).not.toBe(original)
    expect(key({ ...first, version: 2 }, 'start')).not.toBe(original)
    expect(key({ ...first, id: 'other' }, 'start')).not.toBe(original)
    expect(useWorkflowActionKeys().idempotencyKeyFor(first, 'start')).not.toBe(original)
  })

  it('ignores an older page and stops starting requests on disposal', async () => {
    const scope = effectScope()
    const old = pending<{ count: number; results: number[] }>()
    const fetchPage = vi.fn((page: number) =>
      page === 1 ? old.promise : Promise.resolve({ count: 10, results: [2] })
    )
    const list = scope.run(() => useWorkflowList(fetchPage, ref(''), 5))!
    const request = list.loadWorkflows()
    list.currentPage.value = 2
    await list.loadWorkflows()
    old.resolve({ count: 1, results: [1] })
    await request
    expect(fetchPage).toHaveBeenLastCalledWith(2, 5)
    expect(list.workflows.value).toEqual([2])
    expect(list.totalWorkflows.value).toBe(10)
    scope.stop()
    await list.loadWorkflows()
    expect(fetchPage).toHaveBeenCalledTimes(2)
  })

  it('pauses polling during an action, suppresses duplicate clicks and discards a late result', async () => {
    vi.useFakeTimers()
    const scope = effectScope()
    const fetchDetail = vi.fn(async (id: string) => ({ id, running: id === 'running' }))
    const detail = scope.run(() =>
      useWorkflowDetail({
        fetchDetail,
        onLoaded: vi.fn(),
        shouldPoll: (row) => row.running,
        detailError: ref(''),
        actionError: ref(''),
        intervalMs: 20
      })
    )!
    await detail.selectWorkflow('running')
    await vi.advanceTimersByTimeAsync(20)
    expect(fetchDetail).toHaveBeenCalledTimes(2)
    const old = pending<string>()
    const action = vi.fn(() => old.promise)
    const applied = vi.fn()
    const failed = vi.fn()
    const first = detail.runAction(action, applied, failed)
    await detail.runAction(action, applied, failed)
    await vi.advanceTimersByTimeAsync(100)
    expect(action).toHaveBeenCalledTimes(1)
    expect(fetchDetail).toHaveBeenCalledTimes(2)
    await detail.selectWorkflow('complete')
    old.resolve('late')
    await first
    await vi.advanceTimersByTimeAsync(100)
    expect(applied).not.toHaveBeenCalled()
    expect(failed).not.toHaveBeenCalled()
    expect(fetchDetail).toHaveBeenCalledTimes(3)
    expect(detail.acting.value).toBe(false)
    expect(detail.selectedWorkflow.value?.id).toBe('complete')
    scope.stop()
  })
})

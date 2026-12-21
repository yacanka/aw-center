import { createUuid } from '@/shared/utils/uuid'

type VersionedWorkflow = { id: string; version: number }

/** Reuse a key only for retries of the same action, workflow and reviewed version in this screen. */
export function useWorkflowActionKeys<Action extends string>() {
  const keys = new Map<string, string>()

  function idempotencyKeyFor(workflow: VersionedWorkflow, action: Action): string {
    const identity = JSON.stringify([workflow.id, workflow.version, action])
    let key = keys.get(identity)
    if (!key) {
      key = createUuid()
      keys.set(identity, key)
    }
    return key
  }

  return { idempotencyKeyFor, reset: () => keys.clear() }
}

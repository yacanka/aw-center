import { inject, provide, ref, watch, type InjectionKey } from 'vue'
import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import { usePolling } from '@/shared/composables/usePolling'
import {
  checkFollowTarget,
  fetchFollowTargets,
  followKey,
  type FollowTarget
} from '../api/compdocFollows'
import type { IssueProvider, IssueResult } from '../api/issueLookup'

const INTERVAL = 30 * 60 * 1000

const monitorKey: InjectionKey<ReturnType<typeof createFollowMonitor>> = Symbol('documentFollows')

export function provideFollowMonitor(account: () => number | undefined) {
  provide(monitorKey, createFollowMonitor(account))
}

export function useFollowMonitor() {
  return inject(monitorKey, null)
}

/** Keep one in-memory index per signed-in user, with no background work after logout. */
export function createFollowMonitor(account: () => number | undefined) {
  const attentionVersion = ref(0)
  const listUnavailable = ref(false)
  const failures = ref(new Set<string>())
  const disconnected = ref(new Set<string>())

  function status(project: string, providers: IssueProvider[]) {
    return {
      unavailable:
        providers.length > 0 &&
        (listUnavailable.value ||
          providers.some((provider) => failures.value.has(followKey(project, provider)))),
      disconnectedProviders: providers.filter((provider) =>
        disconnected.value.has(followKey(project, provider))
      )
    }
  }
  const polling = usePolling(refresh, INTERVAL)
  let index = { targets: new Map<string, FollowTarget>(), hasFollows: false }
  let loading: ReturnType<typeof loadIndex> | undefined
  const pending = new Map<string, Promise<IssueResult>>()
  let controller: AbortController | undefined

  function stop() {
    polling.stop()
    controller?.abort()
    pending.clear()
    controller = undefined
    loading = undefined
  }

  // A table action and the scheduled scan may reach the same number concurrently.
  function check(
    target: FollowTarget,
    provider: IssueProvider,
    manual: boolean,
    signal: AbortSignal
  ) {
    const key = provider + ':' + followKey(target.project, target.number)
    const active = pending.get(key)
    if (active) return active
    const request = checkFollowTarget(target, provider, manual, signal).finally(() => {
      if (pending.get(key) === request) pending.delete(key)
    })
    pending.set(key, request)
    return request
  }

  async function loadIndex(signal: AbortSignal) {
    try {
      const updated = await fetchFollowTargets(signal)
      if (signal.aborted) return false
      const hadFollows = index.hasFollows
      index = updated
      listUnavailable.value = false
      failures.value.clear()
      disconnected.value.clear()
      return updated.hasFollows || hadFollows
    } catch {
      if (!signal.aborted) listUnavailable.value = true
      return false
    }
  }

  async function refresh() {
    stop()
    if (!account()) return
    controller = new AbortController()
    const { signal } = controller
    loading = loadIndex(signal)
    const needsScan = await loading
    if (signal.aborted) return
    loading = undefined
    if (needsScan) {
      await mapWithConcurrencyLimit([...index.targets.values()], 2, (target) =>
        Promise.all(target.providers.map((provider) => scan(target, provider, signal)))
      )
      if (signal.aborted) return
      // A numberless follow can still produce an overdue delivery reminder.
      attentionVersion.value++
    }
    polling.schedule(true)
  }

  async function scan(target: FollowTarget, provider: IssueProvider, signal: AbortSignal) {
    const key = followKey(target.project, provider)
    if (signal.aborted || disconnected.value.has(key)) return
    try {
      const { error } = await check(target, provider, false, signal)
      if (signal.aborted) return
      if (error === 'Connection required') disconnected.value.add(key)
      if (error && error !== 'Document not found' && error !== 'Not published')
        failures.value.add(key)
    } catch {
      if (!signal.aborted) failures.value.add(key)
    }
  }

  watch(
    account,
    (id, _, cleanup) => {
      index.targets.clear()
      index.hasFollows = false
      disconnected.value.clear()
      failures.value.clear()
      listUnavailable.value = false
      cleanup(stop)
      if (id) void refresh()
    },
    { immediate: true, flush: 'sync' }
  )

  async function manual(
    project: string,
    provider: IssueProvider,
    number: string,
    signal: AbortSignal
  ): Promise<IssueResult | undefined> {
    const current = controller
    if (!current || !account()) return
    try {
      if (loading) await loading
      current.signal.throwIfAborted()
      signal.throwIfAborted()
      const target = index.targets.get(followKey(project, number))
      if (!target?.providers.includes(provider)) return
      const result = await check(target, provider, true, signal)
      current.signal.throwIfAborted()
      if (!signal.aborted) attentionVersion.value++
      return result
    } catch (error) {
      if (signal.aborted) throw error
      return { issue: null, inWork: [], checkedAt: Date.now(), error: 'Lookup failed' }
    }
  }

  return { refresh, attentionVersion, manual, status }
}

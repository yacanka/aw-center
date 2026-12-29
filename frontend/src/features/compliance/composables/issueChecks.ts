import type { Connect } from '@/features/integrations/composables/useConnectionPrompt'
import { computed, reactive, ref, type Ref } from 'vue'
import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import type { ICompDoc } from '../models/compdocs'
import { lookupIssue, type IssueProvider, type IssueResult } from '../api/issueLookup'
import { collectUniqueTechDocumentNumbers } from './table'

export type IssueValues = Partial<Record<IssueProvider, IssueResult | null>>
export type IssueChecks = ReturnType<typeof useCompdocIssueChecks>

/** Shared page and cell checks. A null entry means pending, an absent key means unchecked. */
export function useCompdocIssueChecks(
  rows: Ref<ICompDoc[]>,
  providers: () => readonly IssueProvider[],
  checkFollowed?: (
    provider: IssueProvider,
    number: string,
    signal: AbortSignal
  ) => Promise<IssueResult | undefined>,
  prompt?: Connect,
  project?: () => string
) {
  const values = reactive(new Map<string, IssueValues>())
  const checking = ref(false)
  const progress = ref({ completed: 0, total: 0, failed: 0 })
  const pending = new Map<string, Promise<void>>()
  let scope = new AbortController()
  const connecting = ref(false)
  const batch = ref<{ numbers: string[]; provider: IssueProvider }>()
  const missing = (number: string, provider: IssueProvider) =>
    values.get(number)?.[provider]?.error === 'Connection required'
  const missingProviders = computed(() => {
    const current = batch.value
    return current?.numbers.some((number) => missing(number, current.provider))
      ? [current.provider]
      : []
  })

  function reset() {
    connecting.value = false
    batch.value = undefined
    scope.abort()
    scope = new AbortController()
    values.clear()
    pending.clear()
    progress.value = { completed: 0, total: 0, failed: 0 }
    checking.value = false
  }

  function checkProvider(number: string, provider: IssueProvider) {
    const key = provider + ':' + number
    const current = pending.get(key)
    if (current) return current
    const { signal } = scope
    if (!values.has(number)) values.set(number, {})
    const result = values.get(number)!
    result[provider] = null
    const lookup = checkFollowed
      ? checkFollowed(provider, number, signal).then((result) => {
          signal.throwIfAborted()
          return result ?? lookupIssue(provider, number, signal, project?.())
        })
      : lookupIssue(provider, number, signal, project?.())
    const request = lookup
      .then((value) => {
        if (!signal.aborted) result[provider] = value
      })
      .catch((error) => {
        if (!signal.aborted) throw error
      })
      .finally(() => {
        if (!signal.aborted) pending.delete(key)
      })
    pending.set(key, request)
    return request
  }

  async function connect(provider: IssueProvider, number?: string) {
    if (!prompt || connecting.value || !providers().includes(provider)) return
    const { signal } = scope
    const target = batch.value
    const numbers = number ? [number] : target?.provider === provider ? target.numbers : []
    if (!numbers.length) return
    connecting.value = true
    try {
      if (!(await prompt(provider)) || signal.aborted || (!number && target !== batch.value)) return
      await mapWithConcurrencyLimit(numbers, 4, async (item) => {
        if (!signal.aborted && missing(item, provider)) await checkProvider(item, provider)
      })
      if (signal.aborted || !target || target !== batch.value || target.provider !== provider)
        return
      progress.value.failed = target.numbers.filter(
        (item) => values.get(item)?.[provider]?.error
      ).length
    } finally {
      if (!signal.aborted) connecting.value = false
    }
  }

  async function checkOne(number: string, provider: IssueProvider) {
    if (!providers().includes(provider)) return false
    const { signal } = scope
    await checkProvider(number, provider)
    if (!signal.aborted && !checking.value && missing(number, provider))
      await connect(provider, number)
    return !signal.aborted && Boolean(values.get(number)?.[provider]?.error)
  }

  async function checkAll(provider: IssueProvider) {
    if (!providers().includes(provider) || checking.value || connecting.value) return
    const numbers = collectUniqueTechDocumentNumbers(rows.value)
    const { signal } = scope
    batch.value = { numbers, provider }
    checking.value = true
    progress.value = { completed: 0, total: numbers.length, failed: 0 }
    const run = progress.value
    try {
      await mapWithConcurrencyLimit(numbers, 4, async (number) => {
        if (signal.aborted) return
        if (await checkOne(number, provider)) run.failed++
        run.completed++
      })
      if (!signal.aborted && numbers.length && numbers.every((number) => missing(number, provider)))
        await connect(provider)
    } finally {
      if (!signal.aborted) checking.value = false
    }
  }

  return {
    providers,
    values,
    checking,
    connecting,
    missingProviders,
    connect,
    progress,
    checkOne,
    checkAll,
    reset
  }
}

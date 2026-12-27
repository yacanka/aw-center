import type { Connect } from '@/features/integrations/composables/useConnectionPrompt'
import { computed, reactive, ref, type Ref } from 'vue'
import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import type { ICompDoc } from '../models/compdocs'
import {
  lookupIssue,
  type IssueProvider,
  type IssueResult,
  type IssueSource
} from '../api/issueLookup'
import { collectUniqueTechDocumentNumbers } from './table'

export type IssueValues = Partial<Record<IssueProvider, IssueResult | null>>
export type IssueChecks = ReturnType<typeof useCompdocIssueChecks>

/** Shared page and cell checks. A null entry means pending, an absent key means unchecked. */
export function useCompdocIssueChecks(
  rows: Ref<ICompDoc[]>,
  allowTeamcenter: () => boolean,
  checkFollowed?: (
    provider: IssueProvider,
    number: string,
    signal: AbortSignal
  ) => Promise<IssueResult | undefined>,
  prompt?: Connect,
  project?: () => string,
  enabled: () => boolean = () => true
) {
  const values = reactive(new Map<string, IssueValues>())
  const checking = ref(false)
  const progress = ref({ completed: 0, total: 0, failed: 0 })
  const pending = new Map<string, Promise<void>>()
  let scope = new AbortController()
  const connecting = ref(false)
  const batch = ref<{ numbers: string[]; providers: IssueProvider[] }>({
    numbers: [],
    providers: []
  })
  const missing = (number: string, provider: IssueProvider) =>
    values.get(number)?.[provider]?.error === 'Connection required'
  const missingProviders = computed(() =>
    batch.value.providers.filter((provider) =>
      batch.value.numbers.some((number) => missing(number, provider))
    )
  )

  function reset() {
    connecting.value = false
    batch.value = { numbers: [], providers: [] }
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

  function sources(source: IssueSource) {
    const providers: IssueProvider[] = []
    if (source !== 'teamcenter') providers.push('docproof')
    if (source !== 'docproof' && allowTeamcenter()) providers.push('teamcenter')
    return providers
  }

  async function connect(provider: IssueProvider, number?: string) {
    if (!enabled()) return
    if (!prompt || connecting.value || (provider === 'teamcenter' && !allowTeamcenter())) return
    const { signal } = scope
    const target = batch.value
    const numbers = number ? [number] : target.numbers
    connecting.value = true
    try {
      if (!(await prompt(provider)) || signal.aborted || (!number && target !== batch.value)) return
      await mapWithConcurrencyLimit(numbers, 4, async (item) => {
        if (!signal.aborted && missing(item, provider)) await checkProvider(item, provider)
      })
      if (signal.aborted || target !== batch.value) return
      progress.value.failed = target.numbers.filter((item) =>
        target.providers.some((key) => values.get(item)?.[key]?.error)
      ).length
    } finally {
      if (!signal.aborted) connecting.value = false
    }
  }

  async function checkOne(number: string, source: IssueSource = 'both') {
    if (!enabled()) return false
    const providers = sources(source)
    const { signal } = scope
    await Promise.all(providers.map((provider) => checkProvider(number, provider)))
    if (
      !signal.aborted &&
      !checking.value &&
      providers.length &&
      providers.every((key) => missing(number, key))
    )
      await connect(providers[0], number)
    return providers.some((provider) => values.get(number)?.[provider]?.error)
  }

  async function checkAll(source: IssueSource = 'both') {
    if (!enabled()) return
    if (checking.value || connecting.value) return
    const numbers = collectUniqueTechDocumentNumbers(rows.value)
    const { signal } = scope
    const providers = sources(source)
    batch.value = { numbers, providers }
    checking.value = true
    progress.value = { completed: 0, total: numbers.length, failed: 0 }
    const run = progress.value
    try {
      // Two parallel providers per document, at most four requests at once.
      await mapWithConcurrencyLimit(numbers, source === 'both' ? 2 : 4, async (number) => {
        if (signal.aborted) return
        if (await checkOne(number, source)) run.failed++
        run.completed++
      })
      if (
        !signal.aborted &&
        numbers.length &&
        providers.length &&
        providers.every((key) => numbers.every((number) => missing(number, key)))
      )
        await connect(providers[0])
    } finally {
      if (!signal.aborted) checking.value = false
    }
  }

  return {
    enabled,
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

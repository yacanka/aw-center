import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import { ref, type Ref } from 'vue'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { searchDocproof } from '@/features/integrations/api/docproof'
import type { IssueValues } from '@/features/compliance/composables/issueColumns'
import {
  collectUniqueTechDocumentNumbers,
  waitForRetry
} from '@/features/compliance/composables/table'

const CONCURRENCY_LIMIT = 4
const RETRY_LIMIT = 1
const RETRY_DELAY_MILLISECONDS = 600

/** Manage bounded, retryable DocProof issue checks for visible documents. */
export function useCompdocIssueChecks(rows: Ref<ICompDoc[]>, issueValues: Ref<IssueValues>) {
  const checking = ref(false)
  const progress = ref({ completed: 0, total: 0 })

  async function checkAll() {
    if (checking.value) return
    const values = issueValues.value
    const numbers = collectUniqueTechDocumentNumbers(rows.value)
    checking.value = true
    progress.value = { completed: 0, total: numbers.length }
    const run = progress.value
    try {
      const results = await mapWithConcurrencyLimit(numbers, CONCURRENCY_LIMIT, (number) =>
        checkOne(number, values, run)
      )
      if (values !== issueValues.value) return
      reportResults(results.filter((result) => result).length, results.length)
    } finally {
      if (values === issueValues.value) checking.value = false
    }
  }

  function reset() {
    issueValues.value = {}
    progress.value = { completed: 0, total: 0 }
    checking.value = false
  }

  async function checkOne(number: string, values: IssueValues, run: { completed: number }) {
    if (values !== issueValues.value) return false
    values[number] = null
    try {
      values[number] = String(await searchWithRetry(number, values))
      return true
    } catch {
      values[number] = undefined
      return false
    } finally {
      run.completed += 1
    }
  }

  async function searchWithRetry(number: string, values: IssueValues): Promise<unknown> {
    for (let attempt = 0; attempt <= RETRY_LIMIT; attempt++) {
      if (values !== issueValues.value) return
      try {
        return await searchDocproof(number)
      } catch (error) {
        if (attempt === RETRY_LIMIT) throw error
        await waitForRetry(RETRY_DELAY_MILLISECONDS * (attempt + 1))
      }
    }
  }

  return { checking, progress, checkAll, reset }
}

function reportResults(successCount: number, total: number) {
  window.$message.info(
    `Checking the issues is over! Success: ${successCount}, Fail: ${total - successCount}`
  )
}

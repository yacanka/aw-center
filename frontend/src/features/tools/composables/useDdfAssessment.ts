import { ref } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import type { IDdf } from '../models/ddf'
import type { DdfController } from './ddfController'

/** Independent row writes refresh the table, but only the selected row owns the result dialog. */
export function useDdfAssessment(store: DdfController, showResult: (data: string[]) => void) {
  const request = useLatestRequest()
  const reconnectAi = ref(false)
  const conflictId = ref<number>()
  const promptConnection = useConnectionPrompt()

  async function analyze(row: IDdf) {
    if (store.isAssessing(row.id)) return
    const current = request.begin()
    reconnectAi.value = false
    conflictId.value = undefined
    const result = await store.assessment(row)
    if (!current()) return
    if (!result.ok && result.code === 'DDF_ASSESSMENT_CONFLICT') {
      conflictId.value = row.id
      return
    }
    const saved = store.getList.find((entry) => entry.id === row.id)
    if (!saved || saved.comments_revision !== row.comments_revision) return
    if (result.ok) showResult(result.data)
    else if (result.code === 'INTEGRATION_CONNECTION_REQUIRED') {
      reconnectAi.value = true
      void openAiConnection()
    }
  }

  async function openAiConnection() {
    if (await promptConnection('ai-chat')) reconnectAi.value = false
  }

  function invalidate() {
    conflictId.value = undefined
    request.invalidate()
  }
  return { analyze, reconnectAi, openAiConnection, invalidate, conflictId }
}

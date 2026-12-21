import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import type { IDdf } from '../models/ddf'
import type { DdfController } from './ddfController'

/** Independent row writes refresh the table, but only the selected row owns the result dialog. */
export function useDdfAssessment(store: DdfController, showResult: (data: string[]) => void) {
  const request = useLatestRequest()
  const reconnectAi = ref(false)
  const router = useRouter()

  async function analyze(row: IDdf) {
    if (store.isAssessing(row.id)) return
    const current = request.begin()
    reconnectAi.value = false
    const result = await store.assessment(row)
    if (!current()) return
    const saved = store.getList.find((entry) => entry.id === row.id)
    if (!saved || saved.comments_revision !== row.comments_revision) return
    if (result.ok) showResult(result.data)
    else reconnectAi.value = result.code === 'INTEGRATION_CONNECTION_REQUIRED'
  }

  function openAiConnection() {
    void router.push({ name: 'integrations', query: { connect: 'ai-chat' } })
  }

  return { analyze, reconnectAi, openAiConnection, invalidate: request.invalidate }
}

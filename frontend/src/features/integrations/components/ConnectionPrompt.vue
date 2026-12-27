<script setup lang="ts">
import { onBeforeUnmount, onMounted, shallowRef } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { showErrorMessage } from '@/shared/services/notify'
import { fetchPersonalConnection, type PersonalConnectionDetails } from '../api/personalConnection'
import type { ConnectionRequest } from '../composables/useConnectionPrompt'
import JiraConnection from '../jira/components/JiraConnection.vue'
import PersonalIntegrationConnection from './PersonalIntegrationConnection.vue'

const props = defineProps<{ request: ConnectionRequest }>()
const names = {
  'ai-chat': 'AI Chat',
  docproof: 'DocProof',
  numarator: 'Numarator',
  teamcenter: 'Teamcenter'
}
const details = shallowRef<PersonalConnectionDetails>()
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())
onMounted(async () => {
  const { provider, finish } = props.request
  if (provider === 'jira') return
  try {
    const status = await fetchPersonalConnection(provider, controller.signal)
    if (controller.signal.aborted) return
    if (status.state === 'connected' && status.configured && status.can_connect) {
      if (provider === 'ai-chat') {
        const { useAssistantStore } = await import('@/features/assistant/stores/assistant')
        if (!controller.signal.aborted) void useAssistantStore().loadCatalog(true)
      }
      return finish(true)
    }
    details.value = status
  } catch (error) {
    if (controller.signal.aborted) return
    showErrorMessage(formatApiErrorFeedback(error))
    finish(false)
  }
})
</script>

<template>
  <JiraConnection
    v-if="request.provider === 'jira'"
    :show="true"
    :warning="request.warning || ''"
    :saved-token-invalid="!!request.savedTokenInvalid"
    @update:show="!$event && request.finish(false)"
    @connected="request.finish(true)"
  />
  <PersonalIntegrationConnection
    v-else-if="details"
    prompt
    :provider="request.provider"
    :name="names[request.provider]"
    :configured="details.configured"
    :connection="{ ...details, mode: 'personal' }"
    @cancel="request.finish(false)"
    @change="$event.state === 'connected' && request.finish(true)"
  />
</template>

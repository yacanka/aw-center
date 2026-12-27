<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onBeforeUnmount, ref, watch } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  fetchPersonalConnection,
  type PersonalConnectionCapability,
  type PersonalConnectionStatus,
  type PersonalProvider
} from '../api/personalConnection'
import PersonalIntegrationConnection from './PersonalIntegrationConnection.vue'

const props = defineProps<{ provider: PersonalProvider; name: string }>()
const emit = defineEmits<{ change: [status: PersonalConnectionStatus] }>()
const connection = ref<PersonalConnectionCapability | null>(null)
const configured = ref(false)
const loading = ref(false)
const error = ref<ErrorFeedback>('')
let controller: AbortController | undefined

watch(() => props.provider, load, { immediate: true })
onBeforeUnmount(() => controller?.abort())

async function load() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  error.value = ''
  connection.value = null
  try {
    const data = await fetchPersonalConnection(props.provider, request.signal)
    if (request.signal.aborted) return
    configured.value = data.configured
    connection.value = { ...data, mode: 'personal' }
  } catch (cause) {
    if (!request.signal.aborted) error.value = formatApiErrorFeedback(cause)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}
</script>

<template>
  <n-spin v-if="loading" size="small" :aria-label="`Loading ${name} connection`" />
  <n-alert v-else-if="error" type="error" class="app-long-content" role="alert">
    <ErrorMessage :message="error" />
    <n-button text type="primary" @click="load">Retry</n-button>
  </n-alert>
  <PersonalIntegrationConnection
    v-else-if="connection"
    :provider="provider"
    :name="name"
    :configured="configured"
    :connection="connection"
    @change="emit('change', $event)"
  />
</template>

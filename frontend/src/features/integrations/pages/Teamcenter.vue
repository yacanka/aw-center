<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { fetchPersonalConnection } from '../api/personalConnection'
import TeamcenterDocumentIssues from '../components/TeamcenterDocumentIssues.vue'

const props = defineProps<{ developer?: boolean }>()
const TeamcenterAgent = defineAsyncComponent(
  () => import('@/features/tools/pages/teamcenter/TeamcenterAgent.vue')
)
const promptConnection = useConnectionPrompt()
const session = ref<number>()
const checking = ref(true)
const error = ref<ErrorFeedback>('')
let controller: AbortController | undefined

async function connect() {
  const current = controller
  if ((await promptConnection('teamcenter')) && current && !current.signal.aborted)
    await checkSession()
}

async function checkSession(prompt = false) {
  controller?.abort()
  if (!props.developer) return
  const current = new AbortController()
  controller = current
  error.value = ''
  checking.value = true
  try {
    const result = await fetchPersonalConnection('teamcenter', current.signal)
    if (current.signal.aborted) return
    if (!result.configured || !result.can_connect) session.value = undefined
    else if (result.state === 'connected') session.value = result.version
    // Keep an active workbench mounted while its expired session is renewed.
    if (!result.configured)
      error.value = errorText(
        'Ask an administrator to finish Teamcenter setup.',
        'Yöneticinizden Teamcenter kurulumunu tamamlamasını isteyin.'
      )
    else if (!result.can_connect)
      error.value = errorText(
        'Ask an administrator for Teamcenter access.',
        'Yöneticinizden Teamcenter erişimi isteyin.'
      )
    else if (prompt && !session.value) void connect()
  } catch (cause) {
    if (!current.signal.aborted) {
      error.value = formatApiErrorFeedback(cause)
    }
  } finally {
    if (!current.signal.aborted) checking.value = false
  }
}

watch(
  () => props.developer,
  () => {
    session.value = undefined
    void checkSession(true)
  },
  { immediate: true }
)
const refresh = () => void checkSession()
onMounted(() => window.addEventListener('focus', refresh))
onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('focus', refresh)
})
</script>

<template>
  <TeamcenterDocumentIssues v-if="!developer" />
  <n-card v-else-if="!session" title="Teamcenter">
    <n-spin v-if="checking" />
    <n-space v-else vertical>
      <n-alert v-if="error" type="error" role="alert"><ErrorMessage :message="error" /></n-alert>
      <n-text v-else>Connect your Teamcenter session to continue.</n-text>
      <n-flex>
        <n-button type="primary" @click="connect()"> Connect to Teamcenter </n-button>
        <n-button @click="checkSession()">Check again</n-button>
      </n-flex>
    </n-space>
  </n-card>
  <TeamcenterAgent v-else />
</template>

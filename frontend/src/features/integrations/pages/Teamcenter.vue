<script setup lang="ts">
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { formatApiError } from '@/shared/api/apiError'
import { fetchPersonalConnection } from '../api/personalConnection'
import TeamcenterDocumentIssues from '../components/TeamcenterDocumentIssues.vue'

const props = defineProps<{ developer?: boolean }>()
const TeamcenterAgent = defineAsyncComponent(
  () => import('@/features/tools/pages/teamcenter/TeamcenterAgent.vue')
)
const router = useRouter()
const session = ref<number>()
const checking = ref(true)
const error = ref('')
let controller: AbortController | undefined

async function checkSession() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  error.value = ''
  checking.value = true
  try {
    const result = await fetchPersonalConnection('teamcenter', current.signal)
    if (current.signal.aborted) return
    session.value = result.state === 'connected' && result.can_connect ? result.version : undefined
    if (!result.configured) error.value = 'Ask an administrator to finish Teamcenter setup.'
  } catch (cause) {
    if (!current.signal.aborted) {
      session.value = undefined
      error.value = formatApiError(cause)
    }
  } finally {
    if (!current.signal.aborted) checking.value = false
  }
}

watch(
  () => props.developer,
  () => {
    session.value = undefined
    void checkSession()
  },
  { immediate: true }
)
onMounted(() => window.addEventListener('focus', checkSession))
onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('focus', checkSession)
})
</script>

<template>
  <n-card v-if="!session" title="Teamcenter">
    <n-spin v-if="checking" />
    <n-space v-else vertical>
      <n-alert v-if="error" type="error" role="alert">{{ error }}</n-alert>
      <n-text v-else>Connect your Teamcenter session in Integration Hub to continue.</n-text>
      <n-flex>
        <n-button
          type="primary"
          @click="router.push({ name: 'integrations', query: { connect: 'teamcenter' } })"
        >
          Open Integration Hub
        </n-button>
        <n-button @click="checkSession">Check again</n-button>
      </n-flex>
    </n-space>
  </n-card>
  <TeamcenterAgent v-else-if="developer" :key="session" />
  <TeamcenterDocumentIssues v-else :key="session" @reconnect="checkSession" />
</template>

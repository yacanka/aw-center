<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import { useJiraStore } from '../stores/jira'
import JiraConnection from './JiraConnection.vue'

const route = useRoute()
const router = useRouter()
const jira = useJiraStore()
const checking = ref(true)
const disconnecting = ref(false)
const warning = ref('')
const savedTokenInvalid = ref(false)
let disposed = false

const account = computed(() => {
  const user = jira.jiraConnection.user
  if (!user) return ''
  if (!user.display_name || user.display_name === user.username) return user.username
  return user.username ? `${user.display_name} (${user.username})` : user.display_name
})

const showForm = computed({
  get: () => route.query.connect === 'jira' && !checking.value,
  set(show: boolean) {
    if (show) {
      void router.replace({ query: { ...route.query, connect: 'jira' } })
    } else {
      jira.connectionReturn = null
      clearConnectQuery()
    }
  }
})

function clearConnectQuery() {
  if (route.query.connect === 'jira') {
    void router.replace({ query: { ...route.query, connect: undefined } })
  }
}

function finishConnection() {
  if (disposed) return
  const target = route.query.connect === 'jira' ? jira.connectionReturn : null
  jira.connectionReturn = null
  warning.value = ''
  savedTokenInvalid.value = false
  if (target) void router.replace(target)
  else clearConnectQuery()
}

async function disconnect() {
  disconnecting.value = true
  try {
    await jira.disconnectJira()
  } catch {
    // The store reports the safe API error and retains the current connection.
  } finally {
    disconnecting.value = false
  }
}

onMounted(async () => {
  try {
    const connection = await jira.restoreJiraConnection()
    if (connection.state === 'connected') finishConnection()
  } catch (error) {
    warning.value = formatApiError(error)
    savedTokenInvalid.value = getApiErrorCode(error) === 'JIRA_SAVED_TOKEN_INVALID'
  } finally {
    checking.value = false
  }
})

onBeforeUnmount(() => {
  disposed = true
  jira.connectionReturn = null
})
</script>

<template>
  <n-flex align="center" size="small">
    <n-spin v-if="checking" size="small" aria-label="Checking JIRA connection" />
    <template v-else-if="jira.isJiraConnected">
      <n-tag type="success" size="small">Connected</n-tag>
      <n-text v-if="account" class="app-long-content">{{ account }}</n-text>
      <n-button size="small" :loading="disconnecting" @click="disconnect">
        Disconnect from JIRA
      </n-button>
    </template>
    <template v-else>
      <n-tag size="small">Disconnected</n-tag>
      <n-button size="small" @click="showForm = true">Connect to JIRA</n-button>
    </template>
  </n-flex>
  <n-alert v-if="warning && !showForm" type="warning">{{ warning }}</n-alert>
  <JiraConnection
    v-if="showForm"
    v-model:show="showForm"
    :saved-token-invalid="savedTokenInvalid"
    :warning="warning"
    @connected="finishConnection"
  />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import IntegrationConnectionPanel from '@/features/integrations/components/IntegrationConnectionPanel.vue'
import type { ConnectionState } from '@/features/integrations/api/personalConnection'
import type { HubStatus } from '@/features/integrations/models/integrationDiagnostics'
import { useJiraStore } from '../stores/jira'
import JiraConnection from './JiraConnection.vue'

const props = defineProps<{
  openRoute?: string | null
  hub: HubStatus
}>()
const emit = defineEmits<{ connectionState: [state: ConnectionState] }>()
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

const connected = computed(() => !checking.value && jira.isJiraConnected)
const state = computed(() =>
  checking.value ? 'checking' : connected.value ? 'connected' : 'disconnected'
)
watch(state, (value) => emit('connectionState', value), { immediate: true })
const connectionDetail = computed(() => {
  if (checking.value) return ''
  if (connected.value) return account.value
  return warning.value || 'Personal Access Token or Session ID'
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

function openJira() {
  if (props.openRoute && !disconnecting.value) void router.push(props.openRoute)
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
  <IntegrationConnectionPanel
    class="jira-connection"
    name="JIRA"
    connected-label="Connected to JIRA"
    :hub="hub"
    :state="state"
    :detail="connectionDetail"
    fault-stage="Sign-in"
  >
    <template #actions>
      <template v-if="connected">
        <n-button
          v-if="openRoute"
          size="small"
          type="primary"
          :disabled="disconnecting"
          @click="openJira"
        >
          Open JIRA
        </n-button>
        <n-button
          size="small"
          secondary
          aria-label="Disconnect from JIRA"
          :loading="disconnecting"
          @click="disconnect"
        >
          Disconnect
        </n-button>
      </template>
      <n-button v-else-if="!checking" size="small" type="primary" @click="showForm = true">
        Connect to JIRA
      </n-button>
    </template>
  </IntegrationConnectionPanel>
  <JiraConnection
    v-if="showForm"
    v-model:show="showForm"
    :saved-token-invalid="savedTokenInvalid"
    :warning="warning"
    @connected="finishConnection"
  />
</template>

<style scoped>
/* Reserve room for the sign-in path or the account without clipping longer names. */
.jira-connection :deep(.connection-info) {
  min-block-size: 3lh;
}

/* IntegrationFaultPath stacks its icons and labels in narrow cards. */
@container (max-width: 260px) {
  .jira-connection :deep(.connection-info) {
    min-block-size: 6lh;
  }
}
</style>

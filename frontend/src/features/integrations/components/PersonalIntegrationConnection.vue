<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import {
  connectPersonalProvider,
  connectTeamcenter,
  disconnectPersonalProvider,
  fetchPersonalConnection,
  getOpenAllocationsWarning,
  type OpenAllocationsWarning,
  type PersonalConnectionCapability,
  type PersonalConnectionStatus,
  type PersonalProvider
} from '../api/personalConnection'
import IntegrationConnectionPanel from './IntegrationConnectionPanel.vue'
import type { HubStatus } from '../models/integrationDiagnostics'

const props = defineProps<{
  prompt?: boolean
  provider: PersonalProvider
  name: string
  configured: boolean
  connection: PersonalConnectionCapability
  hub?: HubStatus
}>()
const emit = defineEmits<{ cancel: []; change: [status: PersonalConnectionStatus] }>()

const route = useRoute()
const router = useRouter()
const status = ref<PersonalConnectionStatus>(props.connection)
const formVisible = ref(!!props.prompt)
const credential = ref('')
const xsrf = ref('')
const csrf = ref('')
const ready = computed(
  () => credential.value.trim() && (props.provider !== 'teamcenter' || xsrf.value.trim())
)

function clearInputs() {
  credential.value = ''
  xsrf.value = ''
  csrf.value = ''
}
const formError = ref<ErrorFeedback>('')
const operationError = ref<ErrorFeedback>('')
const saving = ref(false)
const disconnecting = ref(false)
const confirmation = ref<OpenAllocationsWarning | null>(null)
const pollPaused = ref(false)
const polling = ref(false)
const pollLimit = 60
let pollAttempts = 0
let pollTimer: ReturnType<typeof setTimeout> | undefined
let pollController: AbortController | undefined
let disposed = false

const credentialLabel = computed(
  () =>
    ({
      'ai-chat': 'Bearer token',
      numarator: 'API token',
      docproof: 'JSESSIONID',
      teamcenter: 'JSESSIONID'
    })[props.provider]
)
const canConnect = computed(() => props.configured && props.connection.can_connect)
const formTitle = computed(() => `Connect to ${props.name}`)
const disconnectTitle = computed(() => `Disconnect from ${props.name}`)
const connectionDetail = computed(() => {
  if (operationError.value) return operationError.value
  if (formError.value && !formVisible.value) return formError.value
  if (status.value.state === 'connected' && canConnect.value)
    return props.provider === 'docproof' ? status.value.name || '' : ''
  if (status.value.state === 'checking' && canConnect.value)
    return pollPaused.value
      ? 'Check status to see whether validation finished.'
      : 'Validating credentials.'
  if (!props.configured)
    return props.hub
      ? 'Ask an administrator to finish setup.'
      : 'The server configuration is incomplete.'
  if (!props.connection.can_connect) return 'Your account needs permission to connect.'
  return credentialLabel.value
})

watch(
  () => props.connection,
  (value) => {
    if (value.version > status.value.version || status.value.state === 'checking')
      updateStatus(value)
  }
)
watch(
  [() => route.query.connect, canConnect, () => status.value.state],
  ([provider, allowed, state]) => {
    if (props.prompt || provider !== props.provider) return
    if (allowed && state === 'disconnected') openForm()
    if (state === 'connected' && !formVisible.value) clearConnectQuery()
  },
  { immediate: true }
)
watch(
  () => status.value.state,
  (state) => {
    if (pollTimer !== undefined) clearTimeout(pollTimer)
    pollTimer = undefined
    pollAttempts = 0
    pollPaused.value = false
    if (state === 'checking' && canConnect.value) schedulePoll()
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  clearInputs()
  disposed = true
  if (pollTimer !== undefined) clearTimeout(pollTimer)
  pollController?.abort()
})

function updateStatus(value: PersonalConnectionStatus) {
  if (disposed || value.version < status.value.version) return
  if (value.version === status.value.version && value.state === status.value.state) return
  operationError.value =
    status.value.state === 'checking' && value.state === 'disconnected'
      ? 'The credential could not be verified. Connect again to retry.'
      : ''
  formError.value = ''
  status.value = value
  emit('change', value)
  if (value.state === 'connected') void refreshAssistantAvailability()
}

function schedulePoll() {
  if (disposed || status.value.state !== 'checking' || pollPaused.value || pollTimer !== undefined)
    return
  pollTimer = setTimeout(() => {
    pollTimer = undefined
    void readStatus()
  }, 1_000)
}

async function readStatus() {
  if (disposed || polling.value) return
  const controller = new AbortController()
  pollController = controller
  polling.value = true
  try {
    const result = await fetchPersonalConnection(props.provider, controller.signal)
    if (disposed || result.version < status.value.version) return
    updateStatus(result)
  } catch (cause) {
    if (!disposed) {
      operationError.value = formatApiErrorFeedback(cause)
      pollPaused.value = true
    }
  } finally {
    polling.value = false
    pollController = undefined
    if (++pollAttempts >= pollLimit) pollPaused.value = true
    schedulePoll()
  }
}

function checkAgain() {
  operationError.value = ''
  pollAttempts = 0
  pollPaused.value = false
  void readStatus()
}

function openForm() {
  if (formVisible.value || !canConnect.value) return
  clearInputs()
  formError.value = ''
  formVisible.value = true
}

function closeForm() {
  clearInputs()
  formVisible.value = false
  if (props.prompt) emit('cancel')
  else clearConnectQuery()
}

function clearConnectQuery() {
  if (route.query.connect === props.provider)
    void router.replace({ query: { ...route.query, connect: undefined } })
}

async function refreshAssistantAvailability() {
  if (props.provider !== 'ai-chat') return
  const { useAssistantStore } = await import('@/features/assistant/stores/assistant')
  const assistant = useAssistantStore()
  if (assistant.catalog || assistant.catalogPending) await assistant.loadCatalog(true)
}

async function connect() {
  const value = credential.value.trim()
  if (saving.value || !ready.value || !canConnect.value) return
  const cookies = {
    jsessionid: value,
    xsrf_token: xsrf.value.trim(),
    _csrf: csrf.value.trim() || undefined
  }
  saving.value = true
  clearInputs()
  formError.value = ''
  operationError.value = ''
  try {
    updateStatus(
      props.provider === 'teamcenter'
        ? await connectTeamcenter(cookies)
        : await connectPersonalProvider(props.provider, value)
    )
    if (!disposed && !props.prompt) closeForm()
  } catch (cause) {
    if (!disposed) {
      formError.value = formatApiErrorFeedback(cause)
      if (getApiErrorCode(cause) === 'INTEGRATION_CONNECTION_CHANGED') {
        await readStatus()
        if (!disposed && !props.prompt && status.value.state !== 'disconnected') closeForm()
      }
    }
  } finally {
    saving.value = false
  }
}

async function disconnect(version?: number) {
  if (disconnecting.value) return
  disconnecting.value = true
  operationError.value = ''
  const expectedVersion = version ?? status.value.version
  try {
    await disconnectPersonalProvider(props.provider, expectedVersion, version !== undefined)
    updateStatus({ state: 'disconnected', version: expectedVersion + 1 })
    confirmation.value = null
    void refreshAssistantAvailability()
  } catch (cause) {
    if (disposed) return
    const warning = getOpenAllocationsWarning(cause)
    if (warning && props.provider === 'numarator') confirmation.value = warning
    else {
      operationError.value = formatApiErrorFeedback(cause)
      if (getApiErrorCode(cause) === 'INTEGRATION_CONNECTION_CHANGED') {
        confirmation.value = null
        await readStatus()
      }
    }
  } finally {
    disconnecting.value = false
  }
}
</script>

<template>
  <IntegrationConnectionPanel
    v-if="!prompt"
    :name="name"
    :state="status.state"
    :detail="connectionDetail"
    :hub="hub"
    :fault-stage="canConnect ? 'Sign-in' : 'Access'"
  >
    <template #actions>
      <slot v-if="status.state === 'connected'" name="connected" :refresh="readStatus" />
      <n-button
        v-if="status.state === 'connected'"
        size="small"
        secondary
        :aria-label="disconnectTitle"
        :loading="disconnecting"
        @click="disconnect()"
      >
        Disconnect
      </n-button>
      <n-button
        v-else-if="status.state === 'checking' && pollPaused"
        size="small"
        secondary
        @click="checkAgain"
      >
        Check status
      </n-button>
      <n-button
        v-else-if="status.state === 'disconnected' && canConnect"
        size="small"
        type="primary"
        @click="openForm"
      >
        {{ formTitle }}
      </n-button>
    </template>
  </IntegrationConnectionPanel>

  <n-modal
    :show="formVisible"
    preset="card"
    :title="formTitle"
    :aria-label="formTitle"
    class="app-modal app-modal--small"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
    @update:show="!$event && closeForm()"
  >
    <n-space v-if="prompt && (status.state === 'checking' || !canConnect)" vertical>
      <n-spin v-if="status.state === 'checking' && !pollPaused" size="small" />
      <div role="status"><ErrorMessage :message="connectionDetail" /></div>
      <n-button v-if="pollPaused" @click="checkAgain">Check status</n-button>
    </n-space>
    <form v-else :aria-busy="saving" @submit.prevent="connect">
      <n-alert v-if="prompt && operationError" type="error" role="alert">
        <ErrorMessage :message="operationError" />
      </n-alert>
      <n-alert v-if="formError" type="error" class="app-long-content" role="alert">
        <ErrorMessage :message="formError" />
      </n-alert>
      <n-p v-if="provider === 'teamcenter'">
        Enter the cookie values from your current Teamcenter session. The connection lasts up to one
        hour or until you sign out.
      </n-p>
      <n-form-item :label="credentialLabel" :label-props="{ for: `${provider}-credential` }">
        <n-input
          v-model:value="credential"
          type="password"
          :disabled="saving"
          :input-props="{ id: `${provider}-credential`, autocomplete: 'one-time-code' }"
        />
      </n-form-item>
      <template v-if="provider === 'teamcenter'">
        <n-form-item label="XSRF-TOKEN" :label-props="{ for: 'teamcenter-xsrf' }">
          <n-input
            v-model:value="xsrf"
            type="password"
            :disabled="saving"
            :input-props="{ id: 'teamcenter-xsrf', autocomplete: 'one-time-code' }"
          />
        </n-form-item>
        <n-form-item label="_csrf (optional)" :label-props="{ for: 'teamcenter-csrf' }">
          <n-input
            v-model:value="csrf"
            type="password"
            :disabled="saving"
            :input-props="{ id: 'teamcenter-csrf', autocomplete: 'one-time-code' }"
          />
        </n-form-item>
      </template>
      <n-flex justify="end">
        <n-button
          attr-type="submit"
          type="primary"
          :loading="saving"
          :disabled="!ready || !canConnect"
        >
          Connect
        </n-button>
      </n-flex>
    </form>
  </n-modal>

  <n-modal
    :show="confirmation !== null"
    preset="card"
    :title="`${disconnectTitle}?`"
    :aria-label="`${disconnectTitle}?`"
    class="app-modal app-modal--small"
    :closable="!disconnecting"
    :mask-closable="!disconnecting"
    :close-on-esc="!disconnecting"
    @update:show="!$event && (confirmation = null)"
  >
    <n-space v-if="confirmation" vertical>
      <n-alert type="warning" role="alert">
        {{ confirmation.count }} open {{ confirmation.count === 1 ? 'allocation' : 'allocations' }}.
        Pending work may need the original token or manual reconciliation after disconnection.
      </n-alert>
      <n-alert v-if="operationError" type="error" class="app-long-content" role="alert">
        <ErrorMessage :message="operationError" />
      </n-alert>
      <n-flex justify="end">
        <n-button :disabled="disconnecting" @click="confirmation = null">Cancel</n-button>
        <n-button type="error" :loading="disconnecting" @click="disconnect(confirmation.version)">
          Disconnect
        </n-button>
      </n-flex>
    </n-space>
  </n-modal>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import InlinePersonalIntegrationConnection from '@/features/integrations/components/InlinePersonalIntegrationConnection.vue'
import type { PersonalConnectionStatus } from '@/features/integrations/api/personalConnection'
import { useSessionStore } from '@/features/session/stores/session'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import {
  type CompDocTracking,
  type CompDocTrackingPreferenceValues,
  docproofTagType,
  fetchCompDocTracking,
  formatTrackingTimestamp,
  refreshCompDocTracking,
  saveCompDocTracking
} from '@/features/compliance/api/compdocTracking'
import CompDocTrackingPreferences from './CompDocTrackingPreferences.vue'
import './CompDocTrackingPanel.css'

const props = defineProps<{
  show: boolean
  document: ICompDoc
  project: string
  canEdit: boolean
}>()
const tracking = ref<CompDocTracking | null>(null)
const router = useRouter()
const session = useSessionStore()
const loading = ref(false)
const actionLoading = ref(false)
const error = ref('')
const reconnectDocProof = ref(false)
const dirty = ref(false)
let loadSequence = 0
onBeforeUnmount(() => {
  loadSequence++
})
watch(
  [() => props.project, () => props.document.id],
  () => {
    ++loadSequence
    tracking.value = null
    dirty.value = false
    loading.value = false
    actionLoading.value = false
    error.value = ''
    reconnectDocProof.value = false
    if (props.show) void load()
  },
  { immediate: true }
)
watch(
  () => props.show,
  (visible) => {
    if (visible && !tracking.value && !loading.value) void load()
  }
)
async function load() {
  if (!props.document.id) return
  const sequence = ++loadSequence
  const documentId = props.document.id
  const project = props.project
  loading.value = true
  error.value = ''
  try {
    const loaded = await fetchCompDocTracking(project, documentId)
    if (sequence !== loadSequence) return
    tracking.value = loaded
    dirty.value = false
  } catch (cause) {
    if (sequence === loadSequence) error.value = formatApiError(cause)
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}
function applyPreferences(value: CompDocTrackingPreferenceValues) {
  if (!tracking.value) return
  Object.assign(tracking.value, value)
  dirty.value = true
}
async function save() {
  if (!tracking.value || !props.document.id || !props.canEdit || actionLoading.value) return
  const sequence = loadSequence
  const documentId = props.document.id
  const project = props.project
  await runAction(async () => {
    const draft = tracking.value!
    const updated = await saveCompDocTracking(project, documentId, {
      responsible_mode: draft.responsible_mode,
      responsible_person_ids: draft.responsible_person_ids,
      notification_enabled: draft.notification_enabled,
      notification_events: draft.notification_events,
      version: draft.version
    }).catch(async (cause) => {
      if (getApiErrorCode(cause) === 'VERSION_CONFLICT' && sequence === loadSequence) {
        const current = await fetchCompDocTracking(project, documentId)
        if (sequence === loadSequence && tracking.value) {
          tracking.value.version = current.version
          tracking.value.responsible_options = current.responsible_options
          throw new Error('Tracking changed. Review your retained selections and save again.')
        }
      }
      throw cause
    })
    if (sequence !== loadSequence) return
    tracking.value = updated
    dirty.value = false
    window.$message.success('Tracking preferences saved.')
  })
}
async function refreshDocProof() {
  if (!tracking.value || !props.document.id || dirty.value) return
  const sequence = loadSequence
  const documentId = props.document.id
  const project = props.project
  await runAction(async () => {
    const updated = await refreshCompDocTracking(project, documentId, tracking.value!.version)
    if (sequence !== loadSequence) return
    tracking.value = updated
    window.$message.success('DocProof evidence refreshed.')
  })
}
function openDocProofConnection() {
  void router.push({ name: 'integrations', query: { connect: 'docproof' } })
}
function handleDocProofConnection(status: PersonalConnectionStatus) {
  if (status.state === 'connected' && reconnectDocProof.value) {
    error.value = ''
    reconnectDocProof.value = false
  }
}
async function runAction(action: () => Promise<void>) {
  const sequence = loadSequence
  actionLoading.value = true
  error.value = ''
  reconnectDocProof.value = false
  try {
    await action()
  } catch (cause) {
    if (sequence === loadSequence) {
      error.value = formatApiError(cause)
      reconnectDocProof.value = getApiErrorCode(cause) === 'INTEGRATION_CONNECTION_REQUIRED'
    }
  } finally {
    if (sequence === loadSequence) actionLoading.value = false
  }
}

async function confirmLeave(): Promise<boolean> {
  if (!dirty.value) return true
  if (actionLoading.value) return false
  return new Promise((resolve) => {
    window.$dialog.warning({
      title: 'Save tracking changes?',
      content: 'The notification and responsible person selections have changed.',
      positiveText: 'Save and leave',
      negativeText: 'Discard and leave',
      onPositiveClick: async () => {
        await save()
        resolve(!dirty.value)
      },
      onNegativeClick: () => {
        dirty.value = false
        resolve(true)
      },
      onClose: () => resolve(false),
      onMaskClick: () => resolve(false),
      onEsc: () => resolve(false)
    })
  })
}
defineExpose({ confirmLeave })
</script>
<template>
  <section class="workspace-section">
    <n-spin :show="loading || actionLoading">
      <n-space v-if="tracking" vertical class="tracking-stack">
        <n-alert v-if="error" type="error" :bordered="false">
          {{ error }}
          <n-button
            v-if="reconnectDocProof && !session.getUser.dashboard_only"
            text
            type="primary"
            @click="openDocProofConnection"
          >
            Connect DocProof
          </n-button>
        </n-alert>
        <n-card title="DocProof revision" size="small">
          <n-flex justify="space-between" align="center" class="tracking-docproof-row">
            <n-flex align="center">
              <n-tag :type="docproofTagType(tracking.docproof_status)">
                {{ tracking.docproof_status }}
              </n-tag>
              <n-text> DocProof issue {{ tracking.docproof_issue || '—' }} </n-text>
            </n-flex>
            <n-button v-if="canEdit" size="small" :disabled="dirty" @click="refreshDocProof">
              Refresh
            </n-button>
          </n-flex>
          <n-text depth="3">
            Last checked {{ formatTrackingTimestamp(tracking.docproof_checked_at) }}
          </n-text>
          <InlinePersonalIntegrationConnection
            v-if="show && canEdit && session.getUser.dashboard_only"
            provider="docproof"
            name="DocProof"
            @change="handleDocProofConnection"
          />
        </n-card>
        <CompDocTrackingPreferences
          :tracking="tracking"
          :disabled="!canEdit || actionLoading"
          :project="project"
          @change="applyPreferences"
          @policy-saved="!dirty && load()"
        />
        <n-alert v-if="dirty" type="info" :bordered="false">
          Save these preferences before checking or sending an alert.
        </n-alert>
        <n-button v-if="canEdit" type="primary" :disabled="!dirty" @click="save">
          Save tracking
        </n-button>
      </n-space>
      <n-alert v-else-if="error" type="error" :bordered="false">
        {{ error }}
        <template #action><n-button size="small" @click="load">Retry</n-button></template>
      </n-alert>
    </n-spin>
  </section>
</template>

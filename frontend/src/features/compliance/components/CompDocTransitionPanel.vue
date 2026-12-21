<script setup lang="ts">
import { computed, ref } from 'vue'
import { todayInIstanbulIso } from '@/shared/utils/time'
import { useDocumentPanel } from '../composables/useDocumentPanel'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { useCompdocStatuses } from '@/features/compliance/composables/statuses'
import {
  transitionCompdoc,
  type TransitionRequest
} from '@/features/compliance/api/compdocLifecycle'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'

const props = defineProps<{
  show: boolean
  project: string
  document: ICompDoc
}>()
const emit = defineEmits<{ changed: [] }>()
const { statuses, loading, error, load } = useCompdocStatuses(
  () => props.project,
  () => props.show
)
const transition = ref<TransitionRequest>(emptyTransition())
const currentWorkflowStatus = computed(() =>
  props.document.status === 'delayed' ? 'to_be_issued' : props.document.status
)
const availableStatuses = computed(() =>
  statuses.value.filter((option) => option.value !== currentWorkflowStatus.value)
)
const canSubmit = computed(
  () =>
    !loading.value &&
    !error.value &&
    statuses.value.some((option) => option.value === transition.value.status) &&
    Boolean(props.document.id && transition.value.version) &&
    Boolean(transition.value.status) &&
    Boolean(transition.value.effective_date) &&
    transition.value.status !== currentWorkflowStatus.value
)

const { busy: saving, run } = useDocumentPanel(props, {
  reset() {
    transition.value = emptyTransition()
  },
  onError(error) {
    if (getApiErrorCode(error) === 'VERSION_CONFLICT') {
      transition.value = emptyTransition()
      emit('changed')
    }
    window.$message.error(formatApiError(error))
  }
})

function emptyTransition(): TransitionRequest {
  return {
    version: props.document.version || 0,
    status: '',
    effective_date: todayInIstanbulIso(),
    next_action_due_date: props.document.next_action_due_date,
    reason: ''
  }
}

function submitTransition() {
  if (!canSubmit.value) {
    window.$message.error('Reload the document before recording a transition.')
    return
  }
  return run(async ({ project, documentId, isCurrent }) => {
    await transitionCompdoc(project, documentId, { ...transition.value })
    if (!isCurrent()) return
    window.$message.success('Lifecycle transition recorded.')
    transition.value = emptyTransition()
    emit('changed')
  })
}
</script>

<template>
  <section class="workspace-section">
    <n-alert type="info" :show-icon="false">
      Status changes are recorded as immutable workflow events.
    </n-alert>
    <n-form label-placement="top">
      <n-grid responsive="screen" cols="1 s:2" :x-gap="12">
        <n-alert v-if="error" type="error"
          >{{ error }} <n-button @click="load">Retry</n-button></n-alert
        >
        <n-form-item-gi label="New status">
          <n-select
            v-model:value="transition.status"
            :options="availableStatuses"
            :loading="loading"
            :disabled="loading || Boolean(error)"
            placeholder="Select a new status"
          />
        </n-form-item-gi>
        <n-form-item-gi label="Effective date">
          <n-date-picker
            v-model:formatted-value="transition.effective_date"
            type="date"
            format="dd.MM.yyyy"
            value-format="yyyy-MM-dd"
          />
        </n-form-item-gi>
        <n-form-item-gi label="Next action due">
          <n-date-picker
            v-model:formatted-value="transition.next_action_due_date"
            type="date"
            format="dd.MM.yyyy"
            value-format="yyyy-MM-dd"
            clearable
          />
        </n-form-item-gi>
        <n-form-item-gi label="Reason (optional)">
          <n-input
            v-model:value="transition.reason"
            maxlength="255"
            show-count
            placeholder="Optional transition explanation"
          />
        </n-form-item-gi>
      </n-grid>
      <n-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submitTransition">
        Save transition
      </n-button>
    </n-form>
  </section>
</template>

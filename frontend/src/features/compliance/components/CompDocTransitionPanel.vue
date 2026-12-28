<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref } from 'vue'
import { todayInIstanbulIso } from '@/shared/utils/time'
import { useDocumentPanel } from '../composables/useDocumentPanel'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { useCompdocStatuses } from '@/features/compliance/composables/statuses'
import {
  transitionCompdoc,
  type TransitionRequest
} from '@/features/compliance/api/compdocLifecycle'
import { formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'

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
const conflict = ref<{ project: string; id: string; status: string }>()
const currentWorkflowStatus = computed(() =>
  props.document.status === 'delayed' ? 'to_be_issued' : props.document.status
)
const availableStatuses = computed(() =>
  statuses.value.filter((option) => option.value !== currentWorkflowStatus.value)
)
const canSubmit = computed(
  () =>
    !conflict.value &&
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
    if (
      conflict.value &&
      props.show &&
      conflict.value.id === props.document.id &&
      conflict.value.project === props.project
    ) {
      void load()
      return
    }
    conflict.value = undefined
    transition.value = emptyTransition()
  },
  onError(error) {
    if (getApiErrorCode(error) === 'VERSION_CONFLICT' && props.document.id) {
      conflict.value = {
        project: props.project,
        id: props.document.id,
        status: currentWorkflowStatus.value
      }
      emit('changed')
      return
    }
    showErrorMessage(formatApiErrorFeedback(error))
  }
})

const awaitingLatest = computed(() => props.document.version === transition.value.version)
function statusLabel(value: string) {
  return statuses.value.find((option) => option.value === value)?.label || value
}
function compareTransition() {
  if (awaitingLatest.value) return emit('changed')
  if (!availableStatuses.value.some((option) => option.value === transition.value.status)) {
    transition.value.status = ''
  }
  transition.value.version = props.document.version || 0
  conflict.value = undefined
}

function emptyTransition(): TransitionRequest {
  return {
    version: props.document.version || 0,
    status: '',
    effective_date: todayInIstanbulIso(),
    reason: ''
  }
}

function submitTransition() {
  if (!canSubmit.value) {
    window.$message.error(
      errorText(
        'Reload the document before recording a transition.',
        'Durum değişikliğini kaydetmeden önce belgeyi yeniden yükleyin.'
      )
    )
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
    <n-alert v-if="conflict" type="warning" role="alert">
      {{
        errorText(
          'This document changed while you were editing. Your reason is still here.',
          'Siz düzenlerken belge değişti. Gerekçeniz korundu.'
        )
      }}
      <p v-if="!awaitingLatest">
        {{ statusLabel(conflict.status) }} → {{ statusLabel(currentWorkflowStatus) }} ·
        {{ errorText('Your selection', 'Seçiminiz') }} · {{ statusLabel(transition.status) }}
      </p>
      <p
        v-if="
          !awaitingLatest && !availableStatuses.some((option) => option.value === transition.status)
        "
      >
        {{
          errorText(
            'This transition is no longer available. Select another status.',
            'Bu geçiş artık kullanılamıyor. Başka bir durum seçin.'
          )
        }}
      </p>
      <n-button :disabled="loading || !!error" @click="compareTransition">
        {{
          awaitingLatest
            ? errorText('Reload current version', 'Güncel sürümü yükle')
            : errorText('Review my draft', 'Taslağımı incele')
        }}
      </n-button>
    </n-alert>
    <n-alert v-else type="info" :show-icon="false">
      Status changes are recorded as immutable workflow events.
    </n-alert>
    <n-form label-placement="top">
      <n-grid responsive="screen" cols="1 s:2" :x-gap="12">
        <n-alert v-if="error" type="error"
          ><ErrorMessage :message="error" /> <n-button @click="load">Retry</n-button></n-alert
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

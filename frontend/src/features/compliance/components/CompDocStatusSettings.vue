<script setup lang="ts">
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref, watch } from 'vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useCompdocStatuses } from '../composables/statuses'
import {
  createCompdocStatus,
  deleteCompdocStatus,
  updatePublicationStage,
  type PublicationStage,
  type CompdocStatus
} from '../api/compdocStatuses'
import { formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'

const props = defineProps<{ project: string; canManage: boolean }>()
const t = useInterfaceText()
const stages = computed(() => [
  { value: 'unknown', label: t('Unclassified') },
  { value: 'pre', label: t('Pre-publication') },
  { value: 'post', label: t('Published') }
])
const { statuses, loading, error, load } = useCompdocStatuses(() => props.project)
const label = ref('')
const saving = ref(false)
watch(
  () => props.project,
  () => {
    label.value = ''
  }
)

async function change(operation: () => Promise<unknown>, clearLabel = false) {
  if (!props.canManage || saving.value) return
  const project = props.project
  saving.value = true
  error.value = ''
  try {
    await operation()
    if (project !== props.project) return
    if (clearLabel) label.value = ''
    await load()
  } catch (failure) {
    if (project === props.project) {
      await load()
      if (project !== props.project || error.value) return
      error.value =
        getApiErrorCode(failure) === 'COMPLIANCE_STATUS_CONFLICT'
          ? errorText(
              'The status list changed. Review the updated list before saving.',
              'Durumlar değişti. Kaydetmeden önce güncel listeyi inceleyin.'
            )
          : formatApiErrorFeedback(failure)
    }
  } finally {
    saving.value = false
  }
}
function remove(item: CompdocStatus) {
  if (item.can_delete) void change(() => deleteCompdocStatus(props.project, item.id))
}
function setStage(item: CompdocStatus, stage: PublicationStage) {
  if (item.stage_locked || item.publication_stage === stage) return
  void change(() => updatePublicationStage(props.project, item.id, item.publication_stage, stage))
}
</script>

<template>
  <n-card title="Statuses" size="small">
    <n-space vertical>
      <n-text depth="3"
        >Shared by everyone in this project. Imports add new statuses automatically.
        {{ t('Publication stages are used by Check Quality.') }}</n-text
      >
      <RecoveryAlert
        v-if="error"
        :message="error"
        :busy="loading || saving"
        :action-label="errorText('Reload statuses', 'Durumları yenile')"
        @action="load"
      />
      <n-space v-if="canManage" align="center">
        <n-input
          v-model:value="label"
          placeholder="New status name"
          aria-label="New status name"
          :maxlength="128"
          :disabled="saving"
          @keyup.enter="label.trim() && change(() => createCompdocStatus(project, label), true)"
        />
        <n-button
          :disabled="!label.trim() || saving || loading"
          :loading="saving"
          @click="change(() => createCompdocStatus(project, label), true)"
          >Add status</n-button
        >
      </n-space>
      <n-spin :show="loading">
        <n-list>
          <n-list-item v-for="item in statuses" :key="item.id">
            <n-flex justify="space-between" align="center">
              <n-space vertical :size="2">
                <n-text>{{ item.label }}</n-text>
                <n-text depth="3"
                  >{{ item.usage_count }} documents<span v-if="item.value === 'unknown'">
                    · Default status cannot be deleted</span
                  ><span v-else-if="!item.can_delete"> · In use</span></n-text
                >
              </n-space>
              <n-flex align="center">
                <n-text depth="3">{{ t('Publication stage') }}</n-text>
                <n-select
                  v-if="canManage && !item.stage_locked"
                  :aria-label="`${t('Publication stage')} · ${item.label}`"
                  size="small"
                  style="width: 180px"
                  :disabled="saving || loading"
                  :options="stages"
                  :value="item.publication_stage"
                  @update:value="setStage(item, $event)"
                />
                <n-text v-else>{{
                  stages.find((stage) => stage.value === item.publication_stage)?.label ||
                  t('Unclassified')
                }}</n-text>
                <n-popconfirm v-if="canManage && item.can_delete" @positive-click="remove(item)">
                  <template #trigger
                    ><n-button size="small" :disabled="saving || loading"
                      >Delete</n-button
                    ></template
                  >
                  Delete {{ item.label }}? Existing history will be preserved.
                </n-popconfirm>
                <n-button v-else-if="canManage" size="small" disabled>Delete</n-button>
              </n-flex>
            </n-flex>
          </n-list-item>
        </n-list>
      </n-spin>
    </n-space>
  </n-card>
</template>

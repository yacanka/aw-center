<template>
  <n-card title="JIRA Subtask Generator">
    <n-grid cols="6" x-gap="12" y-gap="18">
      <n-grid-item span="6">
        <div class="subtask-generator-header">
          <n-form-item
            label="Parent issue URL"
            @input="pasted"
            :label-props="{ for: 'manual-parent' }"
            :show-feedback="false"
          >
            <n-input
              v-model:value="generator.url"
              @keydown.enter.prevent="retry"
              :disabled="busy"
              :input-props="{ id: 'manual-parent' }"
              placeholder="https://jira.example.com/browse/TEST-1"
          /></n-form-item>
          <n-flex class="subtask-generator-actions">
            <n-button
              v-if="generator.url.trim() && !invalidUrl && !fieldsReady && !fieldError"
              :loading="fieldLoading"
              :disabled="busy"
              @click="retry"
              >Look up parent</n-button
            >
            <n-button
              :type="fieldsReady ? 'primary' : 'default'"
              :disabled="busy || !fieldsReady || !!missing"
              @click="createSubtasks"
            >
              {{
                fieldsReady && generator.list.length
                  ? 'Create ' +
                    generator.list.length +
                    (generator.list.length === 1 ? ' subtask' : ' subtasks') +
                    ' for ' +
                    loadedIssue
                  : 'Create subtasks'
              }}
            </n-button>
          </n-flex>
        </div>
        <n-text v-if="invalidUrl" type="warning" role="status">{{
          errorText(
            'Enter a full JIRA issue URL, such as https://jira.example.com/browse/TEST-1.',
            'JIRA görevinin tam bağlantısını girin. Örnek https://jira.example.com/browse/TEST-1.'
          )
        }}</n-text>
        <n-text v-else-if="fieldLoading" role="status">Loading fields…</n-text>
        <SubtaskFieldError
          v-else-if="fieldError"
          :error="fieldError"
          @retry="retry"
          class="field-error"
        />
        <n-text v-else-if="fieldsReady" type="success" role="status"
          >Fields loaded for {{ loadedIssue }}.</n-text
        >
        <RecoveryAlert
          v-if="recovery"
          :data-attention-job="recovery.jobId"
          :message="recovery.message"
          :code="recovery.code"
          :action-label="recovery.actionLabel"
          :secondary-label="recovery.secondaryLabel"
          :busy="busy"
          @action="recovery.action()"
          @secondary="openJobCenter"
        />
        <n-text v-if="fieldsReady && missing" type="warning" role="status"> {{ missing }}</n-text>
        <n-text v-else-if="!fieldsReady && !fieldLoading && !fieldError && !invalidUrl" depth="3"
          >Paste a full JIRA URL or type it and press Enter.</n-text
        >
      </n-grid-item>
      <n-grid-item v-if="loadingBar.show" span="6">
        <n-flex vertical size="small" class="subtask-progress">
          <n-ellipsis v-if="loadingBar.content">
            {{ loadingBar.content }}
          </n-ellipsis>
          <n-progress
            type="line"
            :status="loadingBar.status"
            :percentage="loadingBar.percentage"
            indicator-placement="outside"
            :height="30"
            :processing="loadingBar.status == 'default'"
          />
        </n-flex>
      </n-grid-item>
      <n-grid-item span="6">
        <subtask-list
          v-model:list="generator.list"
          :fields="subtaskFields"
          @dirty="emit('dirty', $event)"
        />
      </n-grid-item>
    </n-grid>
  </n-card>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import SubtaskList from '@/features/integrations/jira/components/SubtaskList.vue'
import { useSubtaskFields } from '../composables/useSubtaskFields'
import { useSubtaskProgress } from '@/features/integrations/jira/composables/useSubtaskProgress'
import type { ISubtaskItem } from '@/features/integrations/jira/models/jira'
import { toSubtaskRequest } from '@/features/integrations/jira/models/subtaskItems'
import { createManualSubtaskJob } from '@/features/integrations/jira/api/jiraSubtasks'
import SubtaskFieldError from '../components/SubtaskFieldError.vue'
const emit = defineEmits<{ dirty: [value: boolean] }>()

const generator = ref({ url: '', list: [] as ISubtaskItem[] })
const {
  fields: subtaskFields,
  fieldError,
  fieldLoading,
  loadedIssue,
  fieldsReady,
  invalidUrl,
  pasted,
  retry
} = useSubtaskFields(() => generator.value.url)
const { loadingBar, busy, submit, recovery, openJobCenter } = useSubtaskProgress('subtask_job')
const missing = computed(() => {
  if (!generator.value.list.length)
    return errorText('Add at least one subtask.', 'En az bir alt görev ekleyin.')
  const row = generator.value.list.findIndex((item) => !item.summary?.trim())
  if (row >= 0)
    return errorText(
      `Enter a summary for subtask ${row + 1}.`,
      `${row + 1}. alt görev için özet girin.`
    )
  const required = subtaskFields.value.filter(
    (f) => f.required && !f.hasDefaultValue && f.id !== 'labels'
  )
  const unsupported = required.find((field) => field.supported === false)
  if (unsupported)
    return (
      errorText('Unsupported required field: ', 'Desteklenmeyen zorunlu alan: ') +
      unsupported.name +
      '.'
    )
  for (const [index, source] of generator.value.list.entries()) {
    const item = toSubtaskRequest(source)
    const values: Record<string, unknown> = {
      ...item.fields,
      description: item.description,
      assignee: item.assignee,
      duedate: item.due_date
    }
    for (const field of required) {
      const value = values[field.id]
      if (
        value == null ||
        (typeof value === 'string' && !value.trim()) ||
        (Array.isArray(value) && !value.length)
      )
        return errorText(
          `Fill in ${field.name} for subtask ${index + 1}.`,
          `${index + 1}. alt görevde “${field.name}” alanını doldurun.`
        )
    }
  }
  return ''
})

async function createSubtasks(): Promise<void> {
  if (busy.value || !fieldsReady.value || missing.value) return
  const issue = loadedIssue.value
  const items = generator.value.list.map(toSubtaskRequest)
  await submit((key) => createManualSubtaskJob(issue, items, key), JSON.stringify([issue, items]))
}
</script>

<style scoped>
.field-error {
  margin-top: 12px;
}
.subtask-generator-header {
  max-width: var(--jira-entry-width);
  align-items: end;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 12px;
  align-items: end;
}

.subtask-progress {
  margin-top: -8px;
}

@media (max-width: 640px) {
  .subtask-generator-header {
    grid-template-columns: minmax(0, 1fr);
  }

  .subtask-generator-actions > .n-button {
    flex: 1;
    max-width: 100%;
    min-height: 34px;
    height: auto;
    padding-block: 8px;
  }
  .subtask-generator-actions :deep(.n-button__content) {
    white-space: normal;
    overflow-wrap: anywhere;
    line-height: 1.3;
  }
}
</style>

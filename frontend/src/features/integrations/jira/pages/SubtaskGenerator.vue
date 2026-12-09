<template>
  <n-card title="JIRA Subtask Generator">
    <n-grid cols="6" x-gap="12" y-gap="18">
      <n-grid-item span="6">
        <div class="subtask-generator-header">
          <n-form-item
            label="Parent issue key or URL"
            :label-props="{ for: 'manual-parent' }"
            :show-feedback="false"
          >
            <n-input
              v-model:value="generator.url"
              :input-props="{ id: 'manual-parent' }"
              placeholder="e.g. TEST-1"
              @keydown.enter.prevent="loadSubtaskFields"
          /></n-form-item>
          <n-flex class="subtask-generator-actions">
            <n-button
              :type="loadedTarget ? 'default' : 'primary'"
              :loading="fieldLoading"
              :disabled="isFieldLoadDisabled"
              @click="loadSubtaskFields"
            >
              Load Fields
            </n-button>
            <n-button
              :type="loadedTarget ? 'primary' : 'default'"
              :disabled="checkGenerateStatus()"
              @click="createSubtasks"
            >
              Create subtasks
            </n-button>
          </n-flex>
        </div>
        <SubtaskFieldError v-if="fieldError" :error="fieldError" class="field-error" />
        <n-text v-else-if="loadedTarget" type="success" role="status"
          >Fields loaded for {{ loadedIssue }}.</n-text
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
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import SubtaskList from '@/features/integrations/jira/components/SubtaskList.vue'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useSubtaskProgress } from '@/features/integrations/jira/composables/useSubtaskProgress'
import type { IJiraField, ISubtaskItem } from '@/features/integrations/jira/models/jira'
import { toSubtaskRequest } from '@/features/integrations/jira/models/subtaskItems'
import {
  createManualSubtaskJob,
  fetchSubtaskFields
} from '@/features/integrations/jira/api/jiraSubtasks'
import SubtaskFieldError from '../components/SubtaskFieldError.vue'
const emit = defineEmits<{ dirty: [value: boolean] }>()
const fieldError = shallowRef<unknown>()

const jiraStore = useJiraStore()
const generator = ref({ url: '', list: [] as ISubtaskItem[] })
const subtaskFields = ref<IJiraField[]>([])
const fieldLoading = ref(false)
const { loadingBar, busy, submit } = useSubtaskProgress('subtask_job')
const isUrlEmpty = computed(() => !generator.value.url.trim())
const isFieldLoadDisabled = computed(
  () => isUrlEmpty.value || fieldLoading.value || !jiraStore.isJiraConnected
)

const loadedIssue = ref('')
const loadedTarget = ref('')
let fieldRequest = 0
watch(
  () => generator.value.url,
  () => {
    fieldError.value = undefined
    fieldRequest++
    loadedTarget.value = ''
    subtaskFields.value = []
    fieldLoading.value = false
  },
  { flush: 'sync' }
)
onBeforeUnmount(() => {
  fieldRequest++
})

function checkGenerateStatus(): boolean {
  return (
    busy.value ||
    loadedTarget.value !== generator.value.url ||
    fieldLoading.value ||
    isUrlEmpty.value ||
    !jiraStore.isJiraConnected
  )
}

async function loadSubtaskFields(): Promise<void> {
  if (isFieldLoadDisabled.value) return
  fieldError.value = undefined
  const request = ++fieldRequest
  const target = generator.value.url
  loadedTarget.value = ''
  fieldLoading.value = true
  try {
    const result = await fetchSubtaskFields(target)
    if (request !== fieldRequest) return
    loadedTarget.value = target
    subtaskFields.value = result.fields
    loadedIssue.value = result.issue
  } catch (error) {
    if (request !== fieldRequest) return
    subtaskFields.value = []
    fieldError.value = error
  } finally {
    if (request === fieldRequest) fieldLoading.value = false
  }
}

async function createSubtasks(): Promise<void> {
  if (checkGenerateStatus()) return
  if (!generator.value.list.length) {
    window.$notification.warning({
      title: 'Warning',
      description: 'No subtask to create.',
      duration: 3000
    })
    return
  }
  const issue = generator.value.url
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
  }
}
</style>

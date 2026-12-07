<template>
  <n-flex justify="center">
    <n-card title="JIRA Subtask Generator" class="app-page-container">
      <n-grid cols="6" x-gap="12" y-gap="18">
        <n-grid-item span="6">
          <div class="subtask-generator-header">
            <n-form-item
              label="Parent JIRA issue"
              :show-feedback="false"
              :label-props="{ for: 'jira-list-parent-issue' }"
            >
              <n-input
                v-model:value="generator.url"
                :input-props="{
                  id: 'jira-list-parent-issue',
                  name: 'parent-issue',
                  autocomplete: 'off',
                  spellcheck: false
                }"
                placeholder="e.g. CHN-42…"
                @keydown.enter.prevent="loadSubtaskFields"
              />
            </n-form-item>
            <n-flex class="subtask-generator-actions">
              <n-button
                type="primary"
                ghost
                :loading="fieldLoading"
                :disabled="isFieldLoadDisabled"
                @click="loadSubtaskFields"
              >
                Load Fields
              </n-button>
              <n-button type="info" ghost :disabled="checkGenerateStatus()" @click="createSubtasks">
                Generate
              </n-button>
            </n-flex>
          </div>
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
          <subtask-list v-model:list="generator.list" :fields="subtaskFields" />
        </n-grid-item>
      </n-grid>
    </n-card>
  </n-flex>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import SubtaskList from '@/features/integrations/jira/components/SubtaskList.vue'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useSubtaskProgress } from '@/features/integrations/jira/composables/useSubtaskProgress'
import type { IJiraField, ISubtaskItem } from '@/features/integrations/jira/models/jira'
import { toSubtaskRequest } from '@/features/integrations/jira/models/subtaskItems'
import {
  createManualSubtaskJob,
  fetchSubtaskFields
} from '@/features/integrations/jira/api/jiraSubtasks'
import { formatApiError } from '@/shared/api/apiError'

const jiraStore = useJiraStore()
const generator = ref({ url: '', list: [] as ISubtaskItem[] })
const subtaskFields = ref<IJiraField[]>([])
const fieldLoading = ref(false)
const { loadingBar, busy, submit } = useSubtaskProgress('subtask_job')
const isUrlEmpty = computed(() => !generator.value.url.trim())
const isFieldLoadDisabled = computed(
  () => isUrlEmpty.value || fieldLoading.value || !jiraStore.isJiraConnected
)

const loadedTarget = ref('')
let fieldRequest = 0
watch(
  () => generator.value.url,
  () => {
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
  const request = ++fieldRequest
  const target = generator.value.url
  loadedTarget.value = ''
  fieldLoading.value = true
  try {
    const result = await fetchSubtaskFields(target)
    if (request !== fieldRequest) return
    loadedTarget.value = target
    subtaskFields.value = result.fields
    window.$notification.success({
      title: 'Fields Loaded',
      description: `${result.issue} sub-task fields are ready.`,
      duration: 3000
    })
  } catch (error) {
    if (request !== fieldRequest) return
    subtaskFields.value = []
    window.$notification.error({
      title: 'Field Load Error',
      description: formatApiError(error),
      duration: 5000
    })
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
.subtask-generator-header {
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

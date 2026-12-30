<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref, watch } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import type { UploadFileInfo } from 'naive-ui'
import type { JiraProject } from '../api/jiraProjects'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { assessWatcherPdf } from '../api/watcher'

const props = defineProps<{ projects: JiraProject[] }>()
const promptConnection = useConnectionPrompt()
const visible = ref(false)
const busy = ref(false)
const selectedProjects = ref<string[]>([])
const files = ref<UploadFileInfo[]>([])
const validPdf = computed(() => {
  const file = files.value[0]?.file
  return !!file?.size && /\.pdf$/i.test(file.name)
})
const answer = ref('')
const error = ref<ErrorFeedback>('')
const reconnect = ref(false)
const assessedFile = ref('')
watch(
  [selectedProjects, files],
  () => {
    answer.value = ''
    error.value = ''
    reconnect.value = false
    assessedFile.value = ''
  },
  { deep: true }
)
const options = computed(() =>
  props.projects.map((project) => ({ label: project.name, value: project.slug }))
)
function open(): void {
  selectedProjects.value = options.value.length === 1 ? [options.value[0].value] : []
  files.value = []
  answer.value = ''
  error.value = ''
  reconnect.value = false
  visible.value = true
}
async function submit(): Promise<void> {
  const file = files.value[0]?.file
  if (!file || !validPdf.value || !selectedProjects.value.length || busy.value) return
  busy.value = true
  error.value = ''
  reconnect.value = false
  answer.value = ''
  try {
    answer.value = (await assessWatcherPdf(file, selectedProjects.value)).assessment
    assessedFile.value = file.name
  } catch (reason) {
    error.value = formatApiErrorFeedback(reason)
    reconnect.value = getApiErrorCode(reason) === 'INTEGRATION_CONNECTION_REQUIRED'
    if (visible.value && reconnect.value) void openAiConnection()
  } finally {
    busy.value = false
  }
}
async function openAiConnection() {
  if (await promptConnection('ai-chat')) {
    reconnect.value = false
    error.value = ''
  }
}
async function copyAssessment(): Promise<void> {
  try {
    await navigator.clipboard.writeText(answer.value)
    window.$message.success('Assessment copied.')
  } catch {
    window.$message.error(
      errorText(
        'Copy was unavailable. Select the assessment text to copy it.',
        'Değerlendirme kopyalanamadı. Metni seçip Ctrl+C ile kopyalayın.'
      )
    )
  }
}
defineExpose({ open })
</script>
<template>
  <n-modal
    v-model:show="visible"
    preset="card"
    title="ECR assessment"
    :mask-closable="!busy"
    :closable="!busy"
    :close-on-esc="!busy"
    content-style="max-height: calc(100dvh - 160px); overflow-y: auto"
    :style="{ width: 'min(860px, 95vw)' }"
  >
    <n-space vertical :size="16">
      <n-alert type="info" :bordered="false"
        >Extracted document fields, including names and technical descriptions, are sent to the
        configured AI service. The PDF file itself is not sent. AI assessment provides a draft for
        specialist review.</n-alert
      >
      <n-form-item label="Affected project">
        <n-select
          :value="selectedProjects[0] ?? null"
          @update:value="(slug: string) => (selectedProjects = [slug])"
          :options="options"
          :disabled="busy"
          aria-label="Affected project"
          :input-props="{ 'aria-label': 'Affected project' }"
          placeholder="Select the project in this ECR"
        />
      </n-form-item>
      <n-form-item label="ECR PDF">
        <n-upload
          :file-list="files"
          @update:file-list="files = $event.slice(-1)"
          accept=".pdf,application/pdf"
          :default-upload="false"
          :disabled="busy"
        >
          <n-upload-dragger>
            <n-space vertical align="center">
              <n-text>Drag and drop an ECR PDF here</n-text>
              <n-button attr-type="button" :disabled="busy"> Choose PDF </n-button>
              <n-text depth="3">Select one PDF document.</n-text>
            </n-space>
          </n-upload-dragger>
        </n-upload>
      </n-form-item>
      <n-alert v-if="error" type="error" role="alert">
        <ErrorMessage :message="error" />
        <n-button v-if="reconnect" text type="primary" @click="openAiConnection">
          Connect AI Chat
        </n-button>
      </n-alert>
      <n-button
        type="primary"
        :loading="busy"
        :disabled="!validPdf || !selectedProjects.length"
        @click="submit"
        >Assess document</n-button
      >
      <n-text v-if="files.length && !validPdf" role="alert" type="error"
        >Choose a non-empty PDF file.</n-text
      >
      <n-text v-if="busy" role="status"
        >Reviewing nine disciplines. This may take a few minutes.</n-text
      >
      <n-card v-if="answer" size="small" title="Assessment result">
        <template #header-extra
          ><n-button size="small" @click="copyAssessment">Copy assessment</n-button></template
        >
        <n-text depth="2">{{ assessedFile }}</n-text>
        <p class="assessment-answer">{{ answer }}</p>
      </n-card>
    </n-space>
  </n-modal>
</template>

<style scoped>
.assessment-answer {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.8;
  margin-bottom: 0;
}
</style>

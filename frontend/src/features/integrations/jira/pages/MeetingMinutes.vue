<template>
  <n-card title="Meeting minutes">
    <n-space vertical>
      <n-upload
        class="minutes-upload"
        accept=".docx"
        :default-upload="false"
        :show-file-list="false"
        :file-list="[]"
        :disabled="Boolean(uploadingFilename) || active"
        @change="choose"
      >
        <n-upload-dragger>
          <n-button
            secondary
            type="primary"
            :loading="Boolean(uploadingFilename)"
            :disabled="active"
            >{{ uploadingFilename ? 'Uploading…' : 'Choose Word document' }}</n-button
          >
          <n-p depth="2">Drop a .docx file here to prepare Jira issue drafts for review.</n-p>
        </n-upload-dragger>
      </n-upload>
      <n-flex v-if="selected" align="center">
        <n-text class="source-name">{{ selected.name }}</n-text>
        <n-button type="primary" :disabled="active" :loading="!!uploadingFilename" @click="readFile"
          >Analyse minutes and prepare drafts</n-button
        >
      </n-flex>
      <n-text v-if="uploadingFilename" role="status" class="source-name"
        >Uploading {{ uploadingFilename }}</n-text
      >
      <n-alert v-if="error || errorMessage" role="alert" type="error"
        ><ErrorMessage :message="error || errorMessage"
      /></n-alert>
      <template v-if="job && isMeetingMinutesJob(job)">
        <n-flex align="center">
          <n-text class="source-name">
            {{ job.input_name }} ·
            <ErrorMessage :message="errorFeedback(job.message || job.status, job.recovery_hint)" />
          </n-text>
          <router-link
            custom
            :to="{ name: 'jobs', query: { job: job.id } }"
            v-slot="{ href, navigate }"
          >
            <n-button tag="a" text type="primary" :href="href" @click="navigate"
              >Open in Job Center</n-button
            >
          </router-link>
        </n-flex>
        <n-progress v-if="active" type="line" :percentage="job.progress" />
        <JiraIssueDraftPanel v-if="supportsJiraIssueDraft(job)" :key="job.id" :job="job" />
      </template>
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { ref } from 'vue'
import type { UploadFileInfo } from 'naive-ui'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import JiraIssueDraftPanel from '../components/JiraIssueDraftPanel.vue'
import { isMeetingMinutesJob, supportsJiraIssueDraft } from '../models/meetingMinutes'
import { errorFeedback, formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { readMeetingMinutes } from '../api/meetingMinutes'

const { job, active, errorMessage, setJob } = usePageJob('minutes_job')
const uploadingFilename = ref('')
const error = ref<ErrorFeedback>('')
const selected = ref<File | null>(null)
function choose({ file }: { file: UploadFileInfo }) {
  if (uploadingFilename.value || active.value) return
  selected.value = file.file?.size && /\.docx$/i.test(file.file.name) ? file.file : null
  error.value = selected.value ? '' : 'Choose a non-empty .docx file.'
}
async function readFile() {
  const file = selected.value
  if (!file || uploadingFilename.value || active.value) return
  uploadingFilename.value = file.name
  error.value = ''
  try {
    setJob(await readMeetingMinutes(file))
    selected.value = null
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    uploadingFilename.value = ''
  }
}
</script>
<style scoped>
.source-name {
  overflow-wrap: anywhere;
}
.minutes-upload {
  max-width: var(--jira-entry-width);
}
</style>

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
        @change="readFile"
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
      <n-text v-if="uploadingFilename" role="status" class="source-name"
        >Uploading {{ uploadingFilename }}</n-text
      >
      <n-alert v-if="error || errorMessage" role="alert" type="error">{{
        error || errorMessage
      }}</n-alert>
      <template v-if="job && isMeetingMinutesJob(job)">
        <n-flex align="center">
          <n-text class="source-name"
            >{{ job.input_name }} · {{ job.message || job.status }}</n-text
          >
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
import { ref } from 'vue'
import type { UploadFileInfo } from 'naive-ui'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import JiraIssueDraftPanel from '../components/JiraIssueDraftPanel.vue'
import { isMeetingMinutesJob, supportsJiraIssueDraft } from '../models/meetingMinutes'
import { formatApiError } from '@/shared/api/apiError'
import { readMeetingMinutes } from '../api/meetingMinutes'

const { job, active, errorMessage, setJob } = usePageJob('minutes_job')
const uploadingFilename = ref('')
const error = ref('')
async function readFile({ file }: { file: UploadFileInfo }) {
  if (!file.file || uploadingFilename.value || active.value) return
  uploadingFilename.value = file.file.name
  error.value = ''
  try {
    setJob(await readMeetingMinutes(file.file))
  } catch (cause) {
    error.value = formatApiError(cause)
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

<template>
  <n-card title="Meeting minutes">
    <n-space vertical>
      <n-upload
        ref="picker"
        class="minutes-upload"
        accept=".docx"
        :default-upload="false"
        :show-file-list="false"
        :file-list="[]"
        :disabled="busy || active"
        @change="choose"
      >
        <n-upload-dragger>
          <n-button
            secondary
            type="primary"
            :loading="Boolean(uploadingFilename)"
            :disabled="busy || active"
            >{{ uploadingFilename ? 'Uploading…' : 'Choose Word document' }}</n-button
          >
          <n-p depth="2">Drop a .docx file here to prepare Jira issue drafts for review.</n-p>
        </n-upload-dragger>
      </n-upload>
      <n-flex v-if="selected" align="center">
        <n-text class="source-name">{{ selected.name }}</n-text>
        <n-button
          v-if="!reference"
          type="primary"
          :disabled="active || busy"
          :loading="!!uploadingFilename"
          @click="readFile"
          >Analyse minutes and prepare drafts</n-button
        >
      </n-flex>
      <n-text v-if="uploadingFilename" role="status" class="source-name"
        >Uploading {{ uploadingFilename }}</n-text
      >
      <n-text v-if="checking" role="status">{{
        errorText('Checking import status…', 'İçe aktarma durumu kontrol ediliyor…')
      }}</n-text>
      <RecoveryAlert
        v-if="error"
        :message="error"
        :code="code"
        :busy="busy"
        :action-label="
          reference
            ? errorText('Check import status', 'İçe aktarma durumunu kontrol et')
            : replaceFile
              ? replacement
              : undefined
        "
        :secondary-label="reference ? errorText('Open Job Center', 'İş Merkezi’ni aç') : undefined"
        @action="reference ? checkImport() : picker?.openOpenFileDialog()"
        @secondary="router.push({ name: 'jobs' })"
      />
      <RecoveryAlert
        v-else-if="errorMessage"
        :message="errorMessage"
        :busy="busy"
        :action-label="
          job || route.query.minutes_job
            ? errorText('Refresh import status', 'İçe aktarma durumunu yenile')
            : errorText('Open Job Center', 'İş Merkezi’ni aç')
        "
        @action="job || route.query.minutes_job ? refresh() : router.push({ name: 'jobs' })"
      />
      <template v-if="job && isMeetingMinutesJob(job)">
        <RecoveryAlert
          v-if="isFailedJobStatus(job.status)"
          :message="jobFeedback(job)"
          :code="job.error_code"
          :action-label="job.error_code === 'MEETING_MINUTES_INVALID' ? replacement : undefined"
          @action="picker?.openOpenFileDialog()"
        />
        <n-flex align="center">
          <n-text class="source-name">
            {{ job.input_name }} ·
            {{
              isFailedJobStatus(job.status)
                ? jobStatusLabel(job.status)
                : job.message || jobStatusLabel(job.status)
            }}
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
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { UploadFileInfo, UploadInst } from 'naive-ui'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { isFailedJobStatus, type Job } from '@/features/jobs/api/jobs'
import { jobFeedback, jobStatusLabel } from '@/features/jobs/jobFeedback'
import JiraIssueDraftPanel from '../components/JiraIssueDraftPanel.vue'
import {
  isMeetingMinutesJob,
  minutesOutcomeUnknown,
  supportsJiraIssueDraft
} from '../models/meetingMinutes'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { createUuid } from '@/shared/utils/uuid'
import { findMeetingImport, readMeetingMinutes } from '../api/meetingMinutes'

const { job, active, errorMessage, setJob, reset, refresh } = usePageJob('minutes_job')
const route = useRoute()
const router = useRouter()
const picker = ref<UploadInst>()
const uploadingFilename = ref('')
const error = ref<ErrorFeedback>('')
const code = ref<string>()
const replaceFile = ref(false)
const replacement = computed(() => errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç'))
const reference = ref('')
const checking = ref(false)
const busy = computed(() => Boolean(uploadingFilename.value) || checking.value)
const selected = ref<File | null>(null)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
function choose({ file }: { file: UploadFileInfo }) {
  if (busy.value || active.value) return
  reference.value = ''
  code.value = undefined
  selected.value = file.file?.size && /\.docx$/i.test(file.file.name) ? file.file : null
  if (selected.value && (job.value || route.query.minutes_job || errorMessage.value)) reset()
  replaceFile.value = !selected.value
  error.value = selected.value
    ? ''
    : errorText('Choose a non-empty .docx file.', 'İçeriği olan bir .docx dosyası seçin.')
}
function acceptImport(result: Job) {
  if (disposed) return
  setJob(result)
  selected.value = null
  reference.value = ''
  code.value = undefined
  error.value = ''
}
async function checkImport() {
  if (disposed || !reference.value || busy.value) return
  checking.value = true
  code.value = undefined
  error.value = ''
  try {
    const found = await findMeetingImport(reference.value)
    if (found) acceptImport(found)
    else
      error.value = errorText(
        'The upload could not be confirmed. Check Job Center for an existing import before uploading again.',
        'Yükleme doğrulanamadı. Yeniden yüklemeden önce İş Merkezi’nde mevcut bir içe aktarma işi olup olmadığını kontrol edin.'
      )
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
    code.value = getApiErrorCode(cause)
  } finally {
    checking.value = false
  }
}
async function readFile() {
  const file = selected.value
  if (!file || busy.value || active.value || reference.value) return
  const requestId = createUuid()
  uploadingFilename.value = file.name
  error.value = ''
  code.value = undefined
  try {
    acceptImport(await readMeetingMinutes(file, requestId))
  } catch (cause) {
    if (minutesOutcomeUnknown(cause)) reference.value = requestId
    else {
      error.value = formatApiErrorFeedback(cause)
      code.value = getApiErrorCode(cause)
      replaceFile.value =
        /^(UPLOAD_|FILE_|MEETING_MINUTES_INVALID)/.test(code.value || '') ||
        [413, 415, 422].includes(
          (cause as { response?: { status: number } })?.response?.status ?? 0
        )
      if (replaceFile.value) selected.value = null
    }
  } finally {
    uploadingFilename.value = ''
  }
  if (reference.value) await checkImport()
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

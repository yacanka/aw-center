<template>
  <n-card title="JIRA DCC Creator">
    <n-space vertical size="large">
      <n-text depth="2">
        Preview the Jira issue before generating a DOCX. Your source and document stay private in
        Job Center.
      </n-text>
      <n-form class="dcc-lookup" label-placement="top" @submit.prevent="previewDcc">
        <n-form-item
          :show-feedback="false"
          :label-props="{ for: 'dcc-issue' }"
          label="JIRA task URL or issue key"
        >
          <n-input
            :input-props="{ id: 'dcc-issue' }"
            v-model:value="issueUrl"
            @update:value="clearPreviewError"
            placeholder="DCC-123 or JIRA browse URL"
          />
        </n-form-item>
        <div v-if="!recoveryLabel">
          <n-button attr-type="submit" type="primary" :loading="submitting" :disabled="!canSubmit">
            {{ errorText('Review document preview', 'Belge önizlemesini incele') }}
          </n-button>
        </div>
      </n-form>

      <RecoveryAlert
        v-if="errorMessage && !checking"
        :message="errorMessage"
        :code="failureCode"
        :action-label="recoveryLabel"
        :busy="submitting || confirming"
        @action="recover"
      />
      <n-text v-if="checking" role="status">{{
        errorText('Checking document status…', 'Belge durumu kontrol ediliyor…')
      }}</n-text>

      <DccCreationPreview
        v-if="currentJob && recovery !== 'status'"
        :job="currentJob"
        :confirming="confirming"
        @confirm="confirmPreview"
      />
      <DccJobStatus
        v-if="currentJob"
        :job="currentJob"
        :cancelling="cancelling"
        :downloading="downloading"
        @cancel="cancelDocument"
        @open="openJobCenter"
        @download="download"
      />
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import { issueReference } from '../models/issueReference'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { getApiErrorCode } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { jobAccessLost } from '@/features/jobs/jobFeedback'
import DccCreationPreview from '@/features/integrations/jira/components/DccCreationPreview.vue'
import DccJobStatus from '@/features/integrations/jira/components/DccJobStatus.vue'
import {
  confirmDccDocumentJob,
  previewDccDocumentJob
} from '@/features/integrations/jira/api/dccJobs'
import {
  isJiraConnectionError,
  useJiraConnectionNavigation
} from '../composables/useJiraConnectionNavigation'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'

const jiraStore = useJiraStore()
const { openJiraConnection } = useJiraConnectionNavigation()
const actions = useLatestRequest()
const checking = ref(false)
const failureCode = ref<string>()
const recovery = ref<'preview' | 'connect' | 'status'>()
const recoveryLabel = computed(() => {
  if (recovery.value === 'preview') return errorText('Refresh preview', 'Önizlemeyi yenile')
  if (recovery.value === 'connect') return errorText('Reconnect JIRA', 'JIRA’ya yeniden bağlan')
  if (recovery.value === 'status') return errorText('Check job status', 'İş durumunu kontrol et')
})
const stalePreviews = new Set([
  'DCC_PREVIEW_EXPIRED',
  'DCC_PREVIEW_SUPERSEDED',
  'DCC_PREVIEW_NOT_FOUND',
  'DCC_PROJECT_CHANGED',
  'DCC_COMPDOC_SOURCE_CHANGED',
  'DCC_SNAPSHOT_INVALID',
  'DCC_READINESS_ACK_REQUIRED',
  'DCC_READINESS_ACK_INVALID'
])
const preview = useIdempotentAction()
const initialUrl = useRoute().query.url
const issueUrl = ref(typeof initialUrl === 'string' ? initialUrl : '')
const submitting = ref(false)
const confirming = ref(false)
const canSubmit = computed(() =>
  Boolean(
    jiraStore.isJiraConnected && issueUrl.value.trim() && !submitting.value && !checking.value
  )
)
const {
  job: currentJob,
  errorMessage,
  cancel,
  cancelling,
  download,
  downloading,
  openJobCenter,
  refresh,
  reset,
  runAction
} = usePageJob('dcc_job')

function beginAction() {
  recovery.value = undefined
  failureCode.value = undefined
  return actions.begin()
}

function cancelDocument() {
  beginAction()
  return cancel()
}

function clearPreviewError() {
  if (recovery.value !== 'preview') return
  recovery.value = undefined
  failureCode.value = undefined
  errorMessage.value = ''
}

async function recover() {
  if (recovery.value === 'preview') return previewDcc()
  const current = actions.capture()
  if (recovery.value === 'connect') {
    const connected = await openJiraConnection(
      failureCode.value === 'JIRA_SAVED_TOKEN_INVALID',
      errorMessage.value
    )
    if (!connected || !current()) return
    errorMessage.value = ''
  } else if (recovery.value === 'status') {
    // A lost confirmation may already have queued this snapshot. Only repeat the read.
    if (checking.value) return
    checking.value = true
    failureCode.value = undefined
    try {
      await refresh()
    } finally {
      checking.value = false
    }
    if (!current() || (errorMessage.value && currentJob.value)) return
  }
  recovery.value = undefined
  failureCode.value = undefined
}

async function previewDcc(): Promise<void> {
  if (!canSubmit.value || recovery.value === 'status' || recovery.value === 'connect') return
  const current = beginAction()
  const issue = issueReference(issueUrl.value) ?? issueUrl.value.trim()
  issueUrl.value = issue
  await runAction(
    submitting,
    () =>
      preview
        .run(issue, (key) => previewDccDocumentJob(issue, key))
        .catch((error) => {
          if (current() && submitting.value) {
            failureCode.value = getApiErrorCode(error)
            if (isJiraConnectionError(error)) recovery.value = 'connect'
          }
          throw error
        }),
    () =>
      window.$notification.success({
        title: errorText('DCC preview ready', 'DCC önizlemesi hazır'),
        description: errorText(
          'Review the captured issue details before generating the document.',
          'Belgeyi oluşturmadan önce görev bilgilerini kontrol edin.'
        ),
        duration: 3000
      })
  )
  if (current() && recovery.value) await recover()
}

async function confirmPreview(warningCodes: string[]): Promise<void> {
  const job = currentJob.value
  if (confirming.value || job?.status !== 'awaiting_confirmation') return
  const current = beginAction()
  const input = issueUrl.value
  let accessLost = false
  await runAction(
    confirming,
    () =>
      confirmDccDocumentJob(job.id, warningCodes).catch((error) => {
        if (current()) {
          failureCode.value = getApiErrorCode(error)
          accessLost = jobAccessLost(error)
          if (
            !accessLost &&
            (!failureCode.value ||
              failureCode.value === 'DCC_PREVIEW_NOT_CONFIRMABLE' ||
              error?.response?.status >= 500)
          )
            recovery.value = 'status'
        }
        throw error
      }),
    () =>
      window.$notification.success({
        title: errorText('DCC queued', 'DCC sıraya alındı'),
        description: errorText(
          'The DOCX will download when ready. Stay on this screen or return to Job Center later.',
          'DOCX hazır olduğunda indirilecek. Bu ekranda bekleyebilir veya daha sonra İşlemlerim bölümünü açabilirsiniz.'
        ),
        duration: 3000
      }),
    true
  )
  if (!current() || !errorMessage.value) return
  if (recovery.value === 'status') return recover()
  const stale = stalePreviews.has(failureCode.value || '')
  if (!stale && !accessLost) return
  // Discard the invalid snapshot and its warning acknowledgement, including on a deep link.
  const problem = errorMessage.value
  reset()
  errorMessage.value = problem
  if (!stale || issueUrl.value !== input) return
  issueUrl.value = job.result_summary.issue_key || input
  if (issueUrl.value) recovery.value = 'preview'
}
</script>
<style scoped>
.dcc-lookup {
  max-width: var(--jira-entry-width);
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 8px;
}
.dcc-lookup > .n-form-item {
  flex: 1 1 16rem;
  min-width: 0;
}
</style>

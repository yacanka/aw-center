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
            placeholder="DCC-123 or JIRA browse URL"
          />
        </n-form-item>
        <div>
          <n-button attr-type="submit" type="primary" :loading="submitting" :disabled="!canSubmit">
            Review document preview
          </n-button>
        </div>
      </n-form>

      <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
        {{ errorMessage }}
      </n-alert>

      <DccCreationPreview
        v-if="currentJob"
        :job="currentJob"
        :confirming="confirming"
        @confirm="confirmPreview"
      />
      <DccJobStatus
        v-if="currentJob"
        :job="currentJob"
        :cancelling="cancelling"
        :downloading="downloading"
        @cancel="cancel"
        @open="openJobCenter"
        @download="download"
      />
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import DccCreationPreview from '@/features/integrations/jira/components/DccCreationPreview.vue'
import DccJobStatus from '@/features/integrations/jira/components/DccJobStatus.vue'
import {
  confirmDccDocumentJob,
  previewDccDocumentJob
} from '@/features/integrations/jira/api/dccJobs'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'

const jiraStore = useJiraStore()
const preview = useIdempotentAction()
const initialUrl = useRoute().query.url
const issueUrl = ref(typeof initialUrl === 'string' ? initialUrl : '')
const submitting = ref(false)
const confirming = ref(false)
const canSubmit = computed(() => Boolean(jiraStore.isJiraConnected && issueUrl.value.trim()))
const {
  job: currentJob,
  errorMessage,
  cancel,
  cancelling,
  download,
  downloading,
  openJobCenter,
  runAction
} = usePageJob('dcc_job')

async function previewDcc(): Promise<void> {
  if (!canSubmit.value) return
  const issue = issueUrl.value.trim()
  await runAction(
    submitting,
    () => preview.run(issue, (key) => previewDccDocumentJob(issue, key)),
    () =>
      window.$notification.success({
        title: 'DCC preview ready',
        description: 'Review the captured issue details before generating the document.',
        duration: 3000
      })
  )
}

async function confirmPreview(warningCodes: string[]): Promise<void> {
  const job = currentJob.value
  if (job?.status !== 'awaiting_confirmation') return
  await runAction(
    confirming,
    () => confirmDccDocumentJob(job.id, warningCodes),
    () =>
      window.$notification.success({
        title: 'DCC queued',
        description: 'The reviewed snapshot is available to the worker.',
        duration: 3000
      })
  )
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

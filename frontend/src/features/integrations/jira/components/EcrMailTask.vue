<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useRouter } from 'vue-router'
import type { UploadFileInfo } from 'naive-ui'
import type { IMsg } from '@/features/tools/models/outlook'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useMailEcrTask } from '../composables/useMailEcrTask'
import type { MailDocument } from '../composables/useMailEcrDocuments'
import EcrMailReview from './EcrMailReview.vue'
import EcrSavedSubtasks from './EcrSavedSubtasks.vue'
import JiraConnection from './JiraConnection.vue'

const props = defineProps<{ message: IMsg | null }>()
const emit = defineEmits<{ consumed: [key: string] }>()
const router = useRouter()
const theme = useThemeVars()
const {
  step,
  jira,
  checking,
  connectionOpen,
  reconnected,
  savedTokenInvalid,
  error,
  initialize,
  documents,
  reviews,
  options,
  reading,
  progress,
  replace,
  selected,
  remaining,
  approved,
  noApproved,
  decided,
  workflows,
  parents,
  attached,
  published,
  busy,
  pending,
  errors,
  retry,
  finished,
  listBusy,
  listProgress
} = useMailEcrTask(props.message, (key) => emit('consumed', key))
const titles = [
  'Connect JIRA',
  'Detect ECR',
  'Get User Approval',
  'Create Task',
  'Add Attachment',
  'Create Sub-task'
]
const blocked = computed(() =>
  workflows.value.filter(
    (w) => errors.value[w.id] || w.allowed_actions.resume || w.status === 'approved'
  )
)
function tone(index: number) {
  if (index < step.value) return 'success'
  if (error.value || (blocked.value.length && !busy.value)) return 'error'
  if (noApproved.value || (index === 2 && !reading.value)) return 'warning'
  return 'info'
}
function upload(doc: MailDocument, info: { file: UploadFileInfo }) {
  const file = info.file.file
  if (!file || reading.value || doc.review) return
  doc.name = file.name
  doc.file = file.size && /\.pdf$/i.test(file.name) ? file : undefined
  doc.error = doc.file ? '' : 'Choose a non-empty PDF file.'
}
function openReview(doc: MailDocument) {
  if (!doc.review?.rejected && doc.review?.workflow?.status !== 'approved') selected.value = doc
}
</script>

<template>
  <n-space vertical size="large">
    <n-card>
      <n-flex align="center" justify="space-between">
        <div>
          <n-h2 style="margin: 0">ECR Task</n-h2>
          <n-text depth="3" class="app-long-content">{{
            message?.mail.subject || 'Outlook Task'
          }}</n-text>
        </div>
        <n-flex>
          <n-button @click="router.push({ name: 'acceleratorOutlook' })">Outlook Task</n-button>
          <n-button @click="router.push({ name: 'ecrTask' })">My ECR workflows</n-button>
        </n-flex>
      </n-flex>
    </n-card>
    <n-grid v-if="reviews.length && step >= 3" cols="1 680:2" :x-gap="12" :y-gap="12">
      <n-grid-item v-for="(doc, index) in documents.filter((d) => d.review)" :key="index">
        <n-card
          v-if="doc.review"
          size="small"
          class="ecr-document"
          @click="openReview(doc)"
          :class="{
            'awaiting-review': !doc.review.rejected && doc.review.workflow?.status !== 'approved'
          }"
        >
          <n-flex align="center" justify="space-between">
            <n-text strong class="app-long-content">{{ doc.review.values.ecr_number }}</n-text>
            <n-tag v-if="doc.review.rejected" type="error">Rejected</n-tag>
            <n-tag v-else-if="doc.review.workflow?.status === 'approved'" type="success"
              >Approved</n-tag
            >
            <n-button
              v-else
              type="primary"
              size="small"
              :aria-label="'Review ' + doc.review.values.ecr_number"
              @click.stop="openReview(doc)"
              >Review</n-button
            >
          </n-flex>
          <div class="app-long-content">{{ doc.review.values.title }}</div>
          <n-text depth="3" class="app-long-content">{{ doc.name }}</n-text>
        </n-card>
      </n-grid-item>
    </n-grid>
    <n-alert
      v-for="(title, i) in titles.slice(0, step)"
      :key="title"
      :title="i + 1 + '. ' + title"
      :type="tone(i + 1)"
    >
      <template #icon v-if="step === i + 1 && (checking || reading || pending || busy || listBusy)">
        <n-spin :size="20" />
      </template>
      <template v-if="i === 0">
        <n-text v-if="jira.isJiraConnected"
          >Connected to JIRA as
          {{
            jira.jiraConnection.user?.display_name || jira.jiraConnection.user?.username
          }}.</n-text
        >
        <n-text v-else-if="checking">Checking your JIRA connection…</n-text>
        <n-button v-else @click="connectionOpen = true">Connect to JIRA</n-button>
        <n-flex v-if="error" align="center">
          <ErrorMessage :message="error" />
          <n-button size="small" @click="initialize">Retry</n-button>
        </n-flex>
      </template>
      <template v-else-if="i === 1">
        <div v-if="reading" role="status">{{ progress }}</div>
        <div v-else>PDFs read · {{ reviews.length || workflows.length }}</div>
        <n-flex
          v-for="(doc, index) in documents.filter((d) => !d.review)"
          :key="index"
          align="center"
        >
          <n-text strong class="app-long-content">{{ doc.name }}</n-text>
          <n-text v-if="doc.skipped">Skipped</n-text>
          <template v-else-if="!reading">
            <ErrorMessage v-if="doc.error" :message="doc.error" />
            <n-button v-if="doc.file" size="small" @click="replace(doc, doc.file)"
              >Read PDF</n-button
            >
            <n-upload
              accept=".pdf,application/pdf"
              :default-upload="false"
              :show-file-list="false"
              :file-list="[]"
              style="width: auto"
              @change="upload(doc, $event)"
            >
              <n-button size="small">Choose PDF</n-button>
            </n-upload>
            <n-button v-if="reviews.length" size="small" @click="doc.skipped = true"
              >Skip file</n-button
            >
          </template>
        </n-flex>
      </template>
      <template v-else-if="i === 2">
        <n-text v-if="noApproved">No ECRs approved. No JIRA tasks will be created.</n-text>
        <n-text v-else-if="remaining"
          >{{ remaining }} awaiting review. Approved ECRs publish automatically after the last
          decision.</n-text
        >
        <n-text v-else>{{ workflows.length }} approved for publication.</n-text>
      </template>
      <template v-else-if="i === 3">
        <div>{{ parents.length }} of {{ workflows.length }} JIRA tasks created.</div>
        <div v-for="w in workflows" :key="w.id" class="app-long-content">
          {{ w.approval.corrections?.ecr_number || w.snapshot.ecr_number }} ·
          {{ w.publication.jira_issue_key || w.status.replaceAll('_', ' ') }}
        </div>
      </template>
      <template v-else-if="i === 4">
        {{ attached.length }} of {{ workflows.length }} original PDFs attached.
        <n-flex
          ><n-tag v-for="w in attached" :key="w.id" type="success">{{
            w.publication.jira_issue_key
          }}</n-tag></n-flex
        >
      </template>
      <template v-else>
        <EcrSavedSubtasks
          :workflows="published"
          @complete="finished = true"
          @busy="listBusy = $event"
          @progress="listProgress = $event"
        />
        <n-text v-if="finished" strong type="success" role="status">All tasks finished</n-text>
        <n-text v-else-if="listBusy" depth="3">{{ listProgress }}% complete</n-text>
      </template>
      <template v-if="(i === 3 || i === 4) && step === i + 1">
        <n-flex v-for="w in blocked" :key="w.id" align="center">
          <n-text strong>{{ w.snapshot.ecr_number }}</n-text>
          <ErrorMessage
            :message="
              errors[w.id] ||
              w.publication.last_error?.detail ||
              'Publication is waiting for confirmation.'
            "
          />
          <n-button size="small" :disabled="busy || !jira.isJiraConnected" @click="retry(w)">
            {{
              errors[w.id]
                ? 'Check status'
                : w.status === 'approved'
                  ? 'Publish approved ECR'
                  : w.status === 'reconciliation_required'
                    ? 'Reconcile with JIRA'
                    : 'Resume publication'
            }}
          </n-button>
        </n-flex>
      </template>
    </n-alert>
  </n-space>
  <EcrMailReview
    v-if="selected?.review && selected.file"
    :review="selected.review"
    :finish-count="remaining === 1 ? approved.length : null"
    :file="selected.file"
    :options="options"
    @reconnect="connectionOpen = true"
    @close="selected = undefined"
    @decided="decided"
  />
  <JiraConnection
    v-if="connectionOpen"
    v-model:show="connectionOpen"
    :saved-token-invalid="savedTokenInvalid"
    :warning="error"
    @connected="reconnected"
  />
</template>

<style scoped>
.ecr-document {
  position: relative;
  height: 100%;
}
.awaiting-review {
  border-color: v-bind('theme.primaryColorSuppl');
  cursor: pointer;
}
.awaiting-review:focus-within,
.awaiting-review:hover {
  box-shadow: 0 0 0 1px v-bind('theme.primaryColor');
}
@media (prefers-reduced-motion: no-preference) {
  .awaiting-review {
    animation: attention 2.5s ease-in-out 2;
  }
  @keyframes attention {
    50% {
      box-shadow: 0 0 0 2px v-bind('theme.primaryColorSuppl');
    }
  }
}
</style>

<template>
  <n-space vertical size="large">
    <n-card>
      <n-flex justify="space-between" align="center">
        <div>
          <n-h2 style="margin: 0">ECR publication workflow</n-h2>
          <n-text depth="3">
            Review an ECR PDF, approve the JIRA publication plan, and track the publication job.
          </n-text>
        </div>
        <n-button :loading="loadingList" @click="loadWorkflows">Refresh</n-button>
      </n-flex>
    </n-card>

    <n-alert v-if="errorMessages.length" type="error" closable @close="dismissError">
      <div v-for="(message, index) in errorMessages" :key="index">
        <ErrorMessage :message="message" />
      </div>
    </n-alert>
    <n-alert v-if="catalog.status === 'error'" type="error" :bordered="false">
      <n-space vertical size="small">
        <n-text
          >The project catalog is unavailable, so AW Center cannot safely authorize a new ECR
          review.</n-text
        >
        <n-button text type="primary" @click="loadProjects">Retry</n-button>
      </n-space>
    </n-alert>

    <n-grid cols="1 980:2" x-gap="16" y-gap="16">
      <n-grid-item>
        <n-card title="Start a reviewed workflow" size="small">
          <n-form label-placement="top" @submit.prevent="createWorkflow">
            <n-form-item label="ECR PDF">
              <n-upload
                v-model:file-list="files"
                accept=".pdf,application/pdf"
                :max="1"
                :default-upload="false"
                :disabled="creating || inspecting"
              >
                <n-upload-dragger>
                  <n-space vertical align="center">
                    <n-text>Drag and drop an ECR PDF here</n-text>
                    <n-button
                      attr-type="button"
                      :disabled="creating || inspecting || files.length >= 1"
                    >
                      Choose PDF
                    </n-button>
                    <n-text depth="3">Select one PDF document.</n-text>
                  </n-space>
                </n-upload-dragger>
              </n-upload>
            </n-form-item>
            <n-text v-if="files.length && !validPdf" type="error" role="alert"
              >Choose a non-empty PDF file.</n-text
            >
            <n-alert v-if="preview" type="info" role="status">
              {{ preview.ecr_number }} · {{ preview.title }} · Source project
              {{ preview.project || 'unspecified' }}
            </n-alert>
            <n-form-item label="Governed projects">
              <n-select
                v-model:value="selectedProjectSlugs"
                :options="projectOptions"
                :disabled="creating || inspecting"
                :loading="catalog.status === 'loading'"
                multiple
                filterable
                :input-props="{ 'aria-label': 'Governed projects' }"
                placeholder="Select every project affected by this ECR"
              />
            </n-form-item>
            <n-alert v-if="catalog.status === 'ready' && !projectOptions.length" type="warning">
              No project grants the JIRA operator role required to create an ECR workflow.
            </n-alert>
            <n-text v-if="preview && !selectedProjectSlugs.length" type="warning"
              >Select the affected projects before saving this review.</n-text
            >
            <n-space justify="end">
              <n-button
                v-if="validPdf && !preview && !selectedProjectSlugs.length"
                type="primary"
                attr-type="button"
                :disabled="catalog.status !== 'ready' || !projectOptions.length"
                :loading="inspecting"
                @click="inspectPdf"
                >Read PDF and identify project</n-button
              >
              <n-button
                v-else
                attr-type="submit"
                type="primary"
                :loading="creating"
                :disabled="!canCreate"
              >
                Save PDF for review
              </n-button>
            </n-space>
          </n-form>
        </n-card>

        <n-card title="My ECR workflows" size="small" class="workflow-list">
          <n-empty
            v-if="!loadingList && !workflows.length"
            description="No ECR reviews have been created yet."
          />
          <n-list v-else bordered>
            <n-list-item v-for="workflow in workflows" :key="workflow.id">
              <n-thing :title="workflow.snapshot.ecr_number" :description="workflow.snapshot.title">
                <template #header-extra>
                  <n-tag :type="statusType(workflow.status)">
                    {{ statusLabel(workflow.status) }}
                  </n-tag>
                </template>
                <n-text depth="3">
                  {{ workflow.project_slugs.join(', ') }} · Updated
                  {{ formatDate(workflow.updated_at) }}
                </n-text>
                <template #action>
                  <n-button
                    size="small"
                    :type="selectedWorkflow?.id === workflow.id ? 'primary' : 'default'"
                    @click="selectWorkflow(workflow.id)"
                  >
                    Review
                  </n-button>
                </template>
              </n-thing>
            </n-list-item>
          </n-list>
          <n-pagination
            v-if="totalWorkflows > pageSize"
            v-model:page="currentPage"
            :page-size="pageSize"
            :item-count="totalWorkflows"
            @update:page="loadWorkflows"
          />
        </n-card>
      </n-grid-item>

      <n-grid-item>
        <n-card v-if="loadingDetail" size="small">
          <n-skeleton text :repeat="8" />
        </n-card>
        <n-empty
          v-else-if="!selectedWorkflow"
          description="Select an ECR workflow to review its immutable snapshot."
        />
        <n-space v-else vertical size="large">
          <n-card size="small" :title="selectedWorkflow.snapshot.ecr_number">
            <template #header-extra>
              <n-flex align="center">
                <n-tag :type="statusType(selectedWorkflow.status)">
                  {{ statusLabel(selectedWorkflow.status) }}
                </n-tag>
                <n-text depth="3">Version {{ selectedWorkflow.version }}</n-text>
              </n-flex>
            </template>
            <n-descriptions label-placement="top" bordered :column="isNarrow ? 1 : 2">
              <n-descriptions-item
                v-for="field in snapshotFields"
                :key="field.key"
                :label="field.label"
                :span="field.wide && !isNarrow ? 2 : 1"
              >
                <span class="app-long-content">{{
                  selectedWorkflow.snapshot[field.key] || '—'
                }}</span>
              </n-descriptions-item>
            </n-descriptions>
          </n-card>

          <n-alert
            v-if="selectedWorkflow.status === 'reconciliation_required'"
            type="error"
            :bordered="false"
          >
            {{
              errorText(
                'The previous external write has an uncertain outcome. Automatic retry is disabled. Check the publication job and JIRA before resuming.',
                'Yayın sonucu doğrulanamadı. Otomatik tekrar kapalı. Devam etmeden önce yayın işini ve JIRA kayıtlarını kontrol edin.'
              )
            }}
            <n-button
              v-if="selectedWorkflow.publication.job_id"
              text
              type="primary"
              @click="
                router.push({ name: 'jobs', query: { job: selectedWorkflow.publication.job_id } })
              "
            >
              {{ errorText('Review publication job', 'Yayın işini incele') }}
            </n-button>
          </n-alert>
          <RecoveryAlert
            v-else-if="selectedWorkflow.publication.last_error"
            :message="formatApiErrorFeedback(selectedWorkflow.publication.last_error)"
            :code="selectedWorkflow.publication.last_error.code"
            :action-label="
              selectedWorkflow.publication.job_id
                ? errorText('Review publication job', 'Yayın işini incele')
                : undefined
            "
            @action="
              selectedWorkflow.publication.job_id &&
              router.push({ name: 'jobs', query: { job: selectedWorkflow.publication.job_id } })
            "
          />
          <n-card
            v-if="selectedWorkflow.approval.corrections"
            title="Approved changes"
            size="small"
          >
            <div
              v-for="(value, key) in selectedWorkflow.approval.corrections"
              :key="key"
              class="app-long-content"
            >
              <strong>{{
                snapshotFields.find((field) => field.key === key)?.label ?? 'ECR number'
              }}</strong>
              · {{ value || '—' }}
            </div>
          </n-card>
          <n-alert v-if="selectedWorkflow.status === 'published'" type="success">
            Published as {{ selectedWorkflow.publication.jira_issue_key }}. Attachment
            {{ selectedWorkflow.publication.attachment_confirmed ? 'confirmed' : 'not confirmed' }}.
            <template v-if="selectedWorkflow.publication.subtasks_total">
              {{ selectedWorkflow.publication.subtasks_confirmed }}/{{
                selectedWorkflow.publication.subtasks_total
              }}
              subtasks confirmed.
            </template>
            <n-button
              v-else-if="
                selectedWorkflow.project_slugs.every((slug) =>
                  catalog.hasJiraRole(slug, 'publisher')
                )
              "
              text
              type="primary"
              @click="
                router.push({
                  name: 'acceleratorOutlook',
                  query: { task: 'ecr', batch: selectedWorkflow.id }
                })
              "
            >
              Subtask list and status
            </n-button>
          </n-alert>

          <n-card title="Approval plan" size="small">
            <n-form label-placement="top" :disabled="!selectedWorkflow.allowed_actions.approve">
              <n-form-item label="JIRA project key" :label-props="{ for: 'ecr-jira-project-key' }">
                <n-input
                  v-model:value="approvalForm.project_key"
                  maxlength="20"
                  :input-props="{
                    id: 'ecr-jira-project-key',
                    name: 'project-key',
                    autocomplete: 'off',
                    spellcheck: false
                  }"
                  placeholder="AWC"
                />
              </n-form-item>
              <n-divider>Bounded subtasks</n-divider>
              <n-empty
                v-if="!approvalForm.subtasks.length"
                description="No subtasks will be created."
              />
              <n-card
                v-for="(subtask, index) in approvalForm.subtasks"
                :key="index"
                size="small"
                :title="'Subtask ' + (index + 1)"
                class="subtask-card"
              >
                <template #header-extra>
                  <n-button
                    text
                    type="error"
                    :disabled="!selectedWorkflow.allowed_actions.approve"
                    :aria-label="`Remove subtask ${index + 1}`"
                    @click="removeSubtask(index)"
                  >
                    Remove
                  </n-button>
                </template>
                <n-form-item label="Summary">
                  <n-input
                    v-model:value="subtask.summary"
                    maxlength="255"
                    show-count
                    :input-props="{ 'aria-label': `Summary for subtask ${index + 1}` }"
                  />
                </n-form-item>
                <n-form-item label="Description">
                  <n-input
                    v-model:value="subtask.description"
                    type="textarea"
                    maxlength="5000"
                    :autosize="{ minRows: 2, maxRows: 5 }"
                    :input-props="{ 'aria-label': `Description for subtask ${index + 1}` }"
                  />
                </n-form-item>
                <n-grid cols="1 640:3" x-gap="12">
                  <n-form-item-gi label="Assignee">
                    <n-input
                      v-model:value="subtask.assignee"
                      maxlength="100"
                      :input-props="{ 'aria-label': `Assignee for subtask ${index + 1}` }"
                    />
                  </n-form-item-gi>
                  <n-form-item-gi label="Priority">
                    <n-input
                      v-model:value="subtask.priority"
                      maxlength="50"
                      :input-props="{ 'aria-label': `Priority for subtask ${index + 1}` }"
                    />
                  </n-form-item-gi>
                  <n-form-item-gi label="Due date">
                    <n-date-picker
                      v-model:formatted-value="subtask.due_date"
                      type="date"
                      value-format="yyyy-MM-dd"
                      format="dd.MM.yyyy"
                      :input-props="{ 'aria-label': `Due date for subtask ${index + 1}` }"
                      clearable
                    />
                  </n-form-item-gi>
                </n-grid>
              </n-card>
              <n-button
                v-if="selectedWorkflow.allowed_actions.approve"
                secondary
                :disabled="approvalForm.subtasks.length >= maxSubtasks"
                @click="addSubtask"
              >
                Add subtask
              </n-button>
            </n-form>
            <n-alert
              v-if="selectedWorkflow.allowed_actions.approve && preflightDirty"
              type="warning"
              role="status"
            >
              Run the JIRA readiness check again before approving the edited plan.
            </n-alert>
            <JiraDraftPreflightPanel
              v-if="selectedWorkflow.allowed_actions.approve"
              :connected="jiraStore.isJiraConnected"
              :busy="acting"
              :stale="preflightDirty"
              :locked="false"
              :result="preflightResult"
              :extra-fields="approvalForm.extra_fields"
              @check="checkEcrPreflight"
              @update-field="updateEcrField"
            >
              <template #incomplete-guidance>
                Update the approval plan and check it again.
              </template>
              <template #connection-action>
                <n-button text type="primary" @click="openJiraConnection()">
                  Connect to JIRA
                </n-button>
              </template>
            </JiraDraftPreflightPanel>
            <n-alert
              v-if="
                selectedWorkflow.allowed_actions.approve && preflightResult?.effectivity_suggestion
              "
              type="info"
              :bordered="false"
            >
              <n-space vertical size="small">
                <n-text
                  >Suggested effectivity:
                  {{ preflightResult.effectivity_suggestion.labels.join('; ') }}</n-text
                >
                <n-button
                  size="small"
                  :disabled="acting || preflightDirty"
                  @click="
                    updateEcrField(
                      'customfield_34115',
                      preflightResult!.effectivity_suggestion!.values
                    )
                  "
                >
                  Use suggestion
                </n-button>
              </n-space>
            </n-alert>
            <template #action>
              <n-space justify="end">
                <n-popconfirm
                  v-if="selectedWorkflow.allowed_actions.reject"
                  @positive-click="rejectWorkflow"
                >
                  <template #trigger>
                    <n-button type="warning" :loading="acting">Reject review</n-button>
                  </template>
                  Reject this exact reviewed version?
                </n-popconfirm>
                <n-button
                  v-if="selectedWorkflow.allowed_actions.approve"
                  type="primary"
                  :loading="acting"
                  :disabled="!canApprove"
                  @click="approveWorkflow"
                >
                  Approve publication plan
                </n-button>
              </n-space>
            </template>
          </n-card>

          <n-card title="Publication" size="small">
            <n-space vertical>
              <n-alert v-if="requiresJiraConnection && !jiraStore.isJiraConnected" type="warning">
                <n-space vertical size="small">
                  <n-text>Connect to JIRA before publishing or resuming.</n-text>
                  <n-button text type="primary" @click="openJiraConnection()">
                    Connect to JIRA
                  </n-button>
                </n-space>
              </n-alert>
              <n-progress
                v-if="selectedWorkflow.status === 'publishing'"
                type="line"
                processing
                :percentage="publicationProgress"
              />
              <n-text v-if="selectedWorkflow.publication.job_status">
                Durable job status:
                {{ selectedWorkflow.publication.job_status.replaceAll('_', ' ') }}
              </n-text>
              <n-space justify="end">
                <n-button
                  v-if="selectedWorkflow.publication.job_id"
                  @click="openJobCenter(selectedWorkflow.publication.job_id)"
                >
                  Open Job Center
                </n-button>
                <n-button
                  v-if="selectedWorkflow.allowed_actions.cancel"
                  type="warning"
                  :loading="acting"
                  @click="cancelPublication"
                >
                  Cancel publication
                </n-button>
                <n-popconfirm
                  v-if="selectedWorkflow.allowed_actions.publish"
                  @positive-click="publishWorkflow"
                >
                  <template #trigger>
                    <n-button type="error" :loading="acting" :disabled="!jiraStore.isJiraConnected">
                      Publish approved ECR
                    </n-button>
                  </template>
                  This starts external JIRA writes for the approved version. Continue?
                </n-popconfirm>
                <n-popconfirm
                  v-if="selectedWorkflow.allowed_actions.resume"
                  @positive-click="resumeWorkflow"
                >
                  <template #trigger>
                    <n-button type="error" :loading="acting" :disabled="!jiraStore.isJiraConnected">
                      {{ errorText('Resume publication', 'Yayına devam et') }}
                    </n-button>
                  </template>
                  {{
                    errorText(
                      'Confirm reconciliation is complete and start a new durable attempt?',
                      'JIRA’daki mevcut kayıtları kontrol ettiniz mi? Devam ederseniz eksik kayıtlar oluşturulabilir.'
                    )
                  }}
                </n-popconfirm>
              </n-space>
            </n-space>
          </n-card>

          <n-card v-if="selectedWorkflow.events?.length" title="Audit history" size="small">
            <n-timeline>
              <n-timeline-item
                v-for="event in selectedWorkflow.events"
                :key="[event.type, event.version, event.created_at].join(':')"
                :title="event.type.replaceAll('_', ' ')"
                :content="'Version ' + event.version"
                :time="formatDate(event.created_at)"
              />
            </n-timeline>
          </n-card>
        </n-space>
      </n-grid-item>
    </n-grid>
  </n-space>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { formatTurkishDateTime as formatDate } from '@/shared/utils/time'
import { useRouter } from 'vue-router'
import type { EcrWorkflowStatus } from '../api/ecrWorkflows'
import { snapshotFields } from '../models/ecr'
import { useJiraConnectionNavigation } from '../composables/useJiraConnectionNavigation'
import { useEcrWorkflow } from '../composables/useEcrWorkflow'
import JiraDraftPreflightPanel from './JiraDraftPreflightPanel.vue'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const router = useRouter()
const { openJiraConnection } = useJiraConnectionNavigation()
const isNarrow = useMediaQuery('(max-width: 640px)')
const {
  workflows,
  totalWorkflows,
  currentPage,
  pageSize,
  loadingList,
  loadWorkflows,
  catalog,
  jiraStore,
  errorMessages,
  dismissError,
  selectedWorkflow,
  acting,
  loadingDetail,
  selectWorkflow,
  files,
  selectedProjectSlugs,
  preview,
  validPdf,
  inspectPdf,
  inspecting,
  creating,
  projectOptions,
  canCreate,
  canApprove,
  requiresJiraConnection,
  publicationProgress,
  loadProjects,
  createWorkflow,
  checkEcrPreflight,
  approveWorkflow,
  rejectWorkflow,
  publishWorkflow,
  resumeWorkflow,
  cancelPublication,
  approvalForm,
  maxSubtasks,
  addSubtask,
  removeSubtask,
  updateEcrField,
  preflightDirty,
  preflightResult
} = useEcrWorkflow()

function openJobCenter(jobId: string): void {
  void router.push({ name: 'jobs', query: { job: jobId } })
}

function statusLabel(status: EcrWorkflowStatus): string {
  return status.replaceAll('_', ' ')
}

function statusType(
  status: EcrWorkflowStatus
): 'default' | 'info' | 'success' | 'warning' | 'error' {
  if (status === 'published') return 'success'
  if (status === 'failed' || status === 'reconciliation_required') return 'error'
  if (status === 'rejected' || status === 'cancelled') return 'warning'
  return status === 'publishing' || status === 'approved' ? 'info' : 'default'
}
</script>

<style scoped>
.workflow-list,
.subtask-card {
  margin-top: 16px;
}
</style>

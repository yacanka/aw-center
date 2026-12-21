<script setup lang="ts">
import { ref } from 'vue'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import {
  createCompdocReview,
  decideCompdocReview,
  fetchCompdocReviews,
  type CompdocReview,
  type CompdocReviewRequest
} from '@/features/compliance/api/compdocLifecycle'
import { useDocumentOptions } from '../composables/useDocumentOptions'
import { useDocumentPanel, type DocumentRequest } from '../composables/useDocumentPanel'

const props = defineProps<{
  show: boolean
  project: string
  document: ICompDoc
  canEdit: boolean
}>()
const emit = defineEmits<{ changed: [] }>()
const reviews = ref<CompdocReview[]>([])
const page = ref(1)
const pageSize = 50
const reviewCount = ref(0)
const decisionNotes = ref<Record<string, string>>({})
const request = ref<CompdocReviewRequest>(emptyRequest())
const { users: assignees, load: loadOptions } = useDocumentOptions(props)
const { busy: loading, run } = useDocumentPanel(props, {
  reset() {
    reviews.value = []
    page.value = 1
    reviewCount.value = 0
    decisionNotes.value = {}
    request.value = emptyRequest()
  },
  load: loadReviews
})

async function loadReviews({ project, documentId, isCurrent }: DocumentRequest, requestedPage = 1) {
  const result = await fetchCompdocReviews(project, documentId, requestedPage, pageSize)
  if (!isCurrent()) return
  reviews.value = result.results
  reviewCount.value = result.count
  page.value = requestedPage
  decisionNotes.value = {}
  if (props.canEdit) await loadOptions('user')
}

function load(requestedPage: number) {
  return run((scope) => loadReviews(scope, requestedPage))
}

function emptyRequest(): CompdocReviewRequest {
  return {
    version: props.document.version || 0,
    kind: 'review',
    assignee: null,
    due_date: null,
    request_note: ''
  }
}

function createReview() {
  if (!props.canEdit) return
  if (
    !props.document.id ||
    !request.value.version ||
    !request.value.assignee ||
    request.value.request_note.trim().length < 3
  ) {
    window.$message.warning('Select an assignee and enter a request note.')
    return
  }
  return run(async (scope) => {
    await createCompdocReview(scope.project, scope.documentId, { ...request.value })
    if (!scope.isCurrent()) return
    request.value = emptyRequest()
    window.$message.success('Review task created.')
    await loadReviews(scope)
  })
}

function decide(task: CompdocReview, status: 'approved' | 'changes_requested' | 'cancelled') {
  const note = decisionNotes.value[task.id] || ''
  if (!props.document.id || note.trim().length < 3) {
    window.$message.warning('Enter a decision note.')
    return
  }
  return run(async (scope) => {
    await decideCompdocReview(scope.project, scope.documentId, task.id, status, note)
    if (!scope.isCurrent()) return
    await loadReviews(scope, page.value)
    if (scope.isCurrent()) emit('changed')
  })
}
</script>

<template>
  <section class="workspace-section">
    <n-card v-if="canEdit" title="New review task" size="small">
      <n-grid responsive="screen" cols="1 s:2" :x-gap="12">
        <n-form-item-gi label="Task type">
          <n-select
            v-model:value="request.kind"
            :options="[
              { label: 'Review', value: 'review' },
              { label: 'Approval', value: 'approval' }
            ]"
          />
        </n-form-item-gi>
        <n-form-item-gi label="Assignee">
          <n-select
            v-model:value="request.assignee"
            :options="assignees.map((item) => ({ label: item.label, value: item.id }))"
            placeholder="Select a project user"
            filterable
          />
        </n-form-item-gi>
        <n-form-item-gi label="Due date">
          <n-date-picker
            v-model:formatted-value="request.due_date"
            type="date"
            format="dd.MM.yyyy"
            value-format="yyyy-MM-dd"
            clearable
          />
        </n-form-item-gi>
        <n-form-item-gi label="Request note">
          <n-input v-model:value="request.request_note" maxlength="500" show-count />
        </n-form-item-gi>
      </n-grid>
      <n-button
        type="primary"
        size="small"
        :disabled="loading || !request.assignee || request.request_note.trim().length < 3"
        @click="createReview"
      >
        Create task
      </n-button>
    </n-card>
    <n-spin :show="loading">
      <n-card v-for="task in reviews" :key="task.id" size="small">
        <n-flex justify="space-between">
          <n-text>{{ task.kind }} · {{ task.assignee_username }}</n-text>
          <n-tag size="small">{{ task.status }}</n-tag>
        </n-flex>
        <n-text depth="3">{{ task.request_note }}</n-text>
        <n-space
          v-if="
            task.allowed_actions.approve ||
            task.allowed_actions.request_changes ||
            task.allowed_actions.cancel
          "
          vertical
        >
          <n-input
            v-model:value="decisionNotes[task.id]"
            maxlength="500"
            placeholder="Decision note"
          />
          <n-flex>
            <n-button
              v-if="task.allowed_actions.approve"
              size="small"
              type="success"
              @click="decide(task, 'approved')"
            >
              Approve
            </n-button>
            <n-button
              v-if="task.allowed_actions.request_changes"
              size="small"
              type="warning"
              @click="decide(task, 'changes_requested')"
            >
              Request changes
            </n-button>
            <n-button
              v-if="task.allowed_actions.cancel"
              size="small"
              quaternary
              type="error"
              @click="decide(task, 'cancelled')"
            >
              Cancel task
            </n-button>
          </n-flex>
        </n-space>
      </n-card>
      <n-empty v-if="!loading && !reviews.length" description="No review tasks." size="small" />
    </n-spin>
    <n-pagination
      v-if="reviewCount > pageSize"
      :page="page"
      :page-size="pageSize"
      :item-count="reviewCount"
      :disabled="loading"
      @update:page="load"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import {
  fetchCompdocWork,
  updateCompdocWork,
  type CompdocWork
} from '@/features/compliance/api/compdocLifecycle'
import type { CompdocReferenceOption } from '@/features/compliance/api/compdocOptions'
import { useDocumentOptions } from '../composables/useDocumentOptions'
import { useDocumentPanel } from '../composables/useDocumentPanel'

const props = defineProps<{
  show: boolean
  project: string
  document: ICompDoc
  canEdit: boolean
}>()
const emit = defineEmits<{ changed: [] }>()
const work = ref<CompdocWork | null>(null)
const reason = ref('')
const { users: ownerOptions, groups: groupOptions, load: loadOptions } = useDocumentOptions(props)
const { busy: loading, run } = useDocumentPanel(props, {
  reset() {
    work.value = null
    reason.value = ''
  },
  async load({ project, documentId, isCurrent }) {
    const loaded = await fetchCompdocWork(project, documentId)
    if (!isCurrent()) return
    work.value = loaded
    if (props.canEdit) await Promise.all([loadOptions('user'), loadOptions('group')])
  }
})
const displayedOwnerOptions = computed(() =>
  includeCurrentOption(ownerOptions.value, work.value?.owner, work.value?.owner_username, 'User')
)
const displayedGroupOptions = computed(() =>
  includeCurrentOption(
    groupOptions.value,
    work.value?.owner_group,
    work.value?.owner_group_name,
    'Team'
  )
)

function save() {
  const draft = work.value
  if (!draft || !props.canEdit) return
  return run(async ({ project, documentId, isCurrent }) => {
    const updated = await updateCompdocWork(project, documentId, {
      version: draft.version,
      owner: draft.owner,
      owner_group: draft.owner_group,
      next_action_due_date: draft.next_action_due_date,
      reason: reason.value
    })
    if (!isCurrent()) return
    work.value = updated
    reason.value = ''
    window.$message.success('Document ownership updated.')
    emit('changed')
  })
}

function includeCurrentOption(
  options: CompdocReferenceOption[],
  currentId: number | null | undefined,
  currentLabel: string | undefined,
  fallbackType: string
) {
  const normalized = options.map((option) => ({ label: option.label, value: option.id }))
  if (
    currentId === null ||
    currentId === undefined ||
    normalized.some(({ value }) => value === currentId)
  ) {
    return normalized
  }
  return [
    { label: currentLabel || `${fallbackType} ${currentId}`, value: currentId },
    ...normalized
  ]
}
</script>

<template>
  <section class="workspace-section">
    <n-spin :show="loading">
      <n-grid v-if="work" responsive="screen" cols="1 s:2" :x-gap="12">
        <n-form-item-gi label="AW Center owner">
          <n-select
            v-model:value="work.owner"
            :options="displayedOwnerOptions"
            :disabled="!canEdit"
            placeholder="Unassigned"
            filterable
            clearable
          />
        </n-form-item-gi>
        <n-form-item-gi label="Owner team">
          <n-select
            v-model:value="work.owner_group"
            :options="displayedGroupOptions"
            :disabled="!canEdit"
            placeholder="Unassigned"
            filterable
            clearable
          />
        </n-form-item-gi>
        <n-form-item-gi label="Next action due">
          <n-date-picker
            v-model:formatted-value="work.next_action_due_date"
            type="date"
            format="dd.MM.yyyy"
            value-format="yyyy-MM-dd"
            :disabled="!canEdit"
            clearable
          />
        </n-form-item-gi>
        <n-form-item-gi v-if="canEdit" label="Change reason (optional)">
          <n-input
            v-model:value="reason"
            maxlength="255"
            show-count
            placeholder="Optional ownership explanation"
          />
        </n-form-item-gi>
      </n-grid>
      <n-button v-if="canEdit && work" size="small" type="primary" :loading="loading" @click="save">
        Save ownership
      </n-button>
    </n-spin>
    <n-text depth="3">Legacy/external responsible: {{ document.responsible || 'None' }}</n-text>
  </section>
</template>

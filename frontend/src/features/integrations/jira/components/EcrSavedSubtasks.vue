<script setup lang="ts">
import { computed, watch } from 'vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import type { EcrWorkflow } from '../api/ecrWorkflows'
import { useEcrSavedSubtasks } from '../composables/useEcrSavedSubtasks'
import SubtaskList from './SubtaskList.vue'

const props = defineProps<{ workflows: EcrWorkflow[] }>()
const emit = defineEmits<{
  complete: []
  busy: [value: boolean]
  progress: [value: number]
}>()
const {
  targets,
  pending,
  rows,
  choosing,
  busy,
  done,
  skipped,
  progress,
  canApply,
  canSkip,
  apply,
  skip,
  restore,
  resume
} = useEcrSavedSubtasks(() => props.workflows)
const hasErrors = computed(() => targets.value.some((target) => target.error))
watch(busy, (value) => emit('busy', value), { immediate: true })
watch(progress, (value) => emit('progress', value), { immediate: true })
watch(done, (value) => {
  if (value) emit('complete')
})
</script>

<template>
  <n-flex vertical>
    <n-text v-if="skipped">Skipped subtask creation.</n-text>
    <template v-else>
      <n-flex v-for="target in targets" :key="target.id" align="center">
        <n-text strong>{{ target.issue }}</n-text>
        <n-text v-if="target.error" type="error" role="alert"
          ><ErrorMessage :message="target.error"
        /></n-text>
        <template v-else-if="target.job">
          <n-text>{{ target.job.message || target.job.status.replaceAll('_', ' ') }}</n-text>
          <n-button
            v-if="['failed', 'reconciliation_required'].includes(target.job.status)"
            size="small"
            :disabled="busy"
            @click="resume(target)"
            >Resume and check existing subtasks</n-button
          >
          <router-link
            custom
            :to="{ name: 'jobs', query: { job: target.job.id } }"
            v-slot="{ href }"
          >
            <n-button text tag="a" :href="href" target="_blank" rel="noopener noreferrer"
              >Open subtask job</n-button
            >
          </router-link>
        </template>
        <n-text v-else depth="3">{{
          target.fields ? 'Awaiting list selection' : 'Checking subtask fields…'
        }}</n-text>
      </n-flex>
      <n-progress v-if="busy || done" type="line" :percentage="progress" :processing="busy" />
      <n-flex v-if="!busy && !done">
        <n-button v-if="hasErrors" @click="restore">Check status and retry</n-button>
        <n-button v-else-if="pending.length" type="primary" @click="choosing = true"
          >Select Subtask List</n-button
        >
        <n-button v-if="canSkip && !choosing" @click="skip">Skip subtasks</n-button>
      </n-flex>
    </template>
  </n-flex>
  <n-modal
    v-if="choosing"
    v-model:show="choosing"
    preset="card"
    title="Select Subtask List"
    aria-label="Select Subtask List"
    class="app-modal app-modal--large"
    :mask-closable="false"
  >
    <n-flex vertical size="large">
      <n-flex align="center">
        <n-text>Apply the same list to</n-text>
        <n-tag v-for="target in pending" :key="target.id">{{ target.issue }}</n-tag>
      </n-flex>
      <SubtaskList v-model:list="rows" :fields="pending[0]?.fields" />
      <n-text v-if="rows.length && !canApply" type="warning">
        Use 1–100 rows with a summary of 1–255 characters each.
      </n-text>
      <n-text v-else role="status">
        {{ rows.length }} per issue · {{ rows.length * pending.length }} JIRA subtasks in total
      </n-text>
    </n-flex>
    <template #action>
      <n-flex justify="end">
        <n-button v-if="canSkip" @click="skip">Skip subtasks</n-button>
        <n-button type="primary" :disabled="!canApply" @click="apply">Apply to all issues</n-button>
      </n-flex>
    </template>
  </n-modal>
</template>

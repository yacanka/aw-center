<script setup lang="ts">
import { computed } from 'vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import type { EcrSnapshot } from '../api/ecrWorkflows'
import { useMailEcrReview } from '../composables/useMailEcrReview'
import type { MailReview } from '../composables/useMailEcrDocuments'
import JiraDraftPreflightPanel from './JiraDraftPreflightPanel.vue'

const props = defineProps<{
  file: File
  finishCount: number | null
  review: MailReview
  options: { label: string; value: string }[]
}>()
const emit = defineEmits<{ close: []; decided: []; reconnect: [] }>()
const {
  jira,
  approvalForm,
  busy,
  error,
  valid,
  decide,
  preflightResult,
  preflightDirty,
  updateEcrField
} = useMailEcrReview(props.file, props.review, () => emit('decided'))
function decisionLabel(approve: boolean) {
  const action = approve ? 'Approve' : 'Reject'
  if (props.finishCount === null) return action
  const count = props.finishCount + Number(approve)
  return count
    ? action + ' and publish ' + count + (count === 1 ? ' JIRA task' : ' JIRA tasks')
    : action
}
const values = computed(() => props.review.values)
// Preserve the two 24-column rows of the Outlook approval form on desktop.
const fields = [
  ['change_class', 'Change Class', '24 600:8 880:3'],
  ['change_type', 'Change Type', '24 600:8 880:4'],
  ['record_of_change', 'Record of Change', '24 600:8 880:4'],
  ['track_type', 'Track Type', '24 600:8 880:3'],
  ['effectivity', 'Effectivity', '24 600:8 880:6'],
  ['requestor', 'Requestor', '24 600:8 880:7'],
  ['originator', 'Configuration Engineer', '24 600:8 880:7'],
  ['ata', 'ATA / IDA', '12 880:2'],
  ['subata', 'Sub-ATA', '12 880:2']
] as const satisfies ReadonlyArray<[keyof EcrSnapshot, string, string]>
const details = [
  ['justification', 'Change Justification'],
  ['proposed_solution', 'Proposed Solution'],
  ['nonimplementation_consequence', 'Consequence of non-implementation'],
  ['impacted_groups', 'Impacted Groups']
] as const satisfies ReadonlyArray<[keyof EcrSnapshot, string]>
</script>

<template>
  <n-modal
    :show="true"
    preset="dialog"
    title="Approve Information"
    aria-label="Approve Information"
    style="width: min(94vw, max(1024px, 60vw))"
    :closable="!busy"
    :mask-closable="false"
    :close-on-esc="!busy"
    @update:show="
      (value: boolean) => {
        if (!value && !busy) emit('close')
      }
    "
  >
    <n-space vertical>
      <n-text depth="3" class="app-long-content">{{ file.name }}</n-text>
      <n-form label-placement="top" :disabled="busy" :show-feedback="false">
        <n-grid responsive="self" item-responsive :cols="24" :x-gap="12" :y-gap="16">
          <n-form-item-gi label="ECR Title" :span="24" required>
            <n-input
              v-model:value="values.title"
              :maxlength="255"
              placeholder="None"
              :input-props="{ 'aria-label': 'ECR Title' }"
            />
          </n-form-item-gi>
          <n-form-item-gi label="ECR No" span="24 600:8 880:4" required>
            <n-input
              v-model:value="values.ecr_number"
              placeholder="None"
              :input-props="{ 'aria-label': 'ECR No' }"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Project" required span="24 600:8 880:6">
            <n-select
              v-model:value="review.projects"
              multiple
              filterable
              max-tag-count="responsive"
              :options="options"
              :disabled="busy || !!review.workflow"
              :input-props="{ 'aria-label': 'Project' }"
              placeholder="Select project"
            />
          </n-form-item-gi>
          <n-form-item-gi
            v-for="[key, label, span] in fields"
            :key="key"
            :label="label"
            :span="span"
          >
            <n-input
              v-model:value="values[key]"
              :maxlength="5000"
              placeholder="None"
              :input-props="{ 'aria-label': label }"
            />
          </n-form-item-gi>
        </n-grid>
        <n-collapse
          style="margin-top: 20px"
          :default-expanded-names="review.projectKey ? [] : ['settings']"
        >
          <n-collapse-item title="Details" name="details">
            <n-space vertical :size="8">
              <n-form-item v-for="[key, label] in details" :key="key" :label="label">
                <n-input
                  v-model:value="values[key]"
                  type="textarea"
                  size="tiny"
                  placeholder="None"
                  :maxlength="5000"
                  :autosize="{ minRows: 1, maxRows: 6 }"
                  :input-props="{ 'aria-label': label }"
                />
              </n-form-item>
            </n-space>
          </n-collapse-item>
          <n-collapse-item
            name="settings"
            :title="
              approvalForm.project_key
                ? 'JIRA · ' + approvalForm.project_key
                : 'JIRA project key required'
            "
          >
            <n-grid cols="1 600:3" :x-gap="12" :y-gap="12">
              <n-form-item-gi label="JIRA project key" required>
                <n-input
                  v-model:value="approvalForm.project_key"
                  :maxlength="20"
                  :input-props="{ 'aria-label': 'JIRA project key' }"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Source project">
                <n-input
                  v-model:value="values.project"
                  :maxlength="5000"
                  :input-props="{ 'aria-label': 'Source project' }"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Initiator">
                <n-input
                  v-model:value="values.initiator"
                  :maxlength="5000"
                  :input-props="{ 'aria-label': 'Initiator' }"
                />
              </n-form-item-gi>
            </n-grid>
          </n-collapse-item>
        </n-collapse>
      </n-form>
      <n-alert v-if="review.projects.length > 9" type="warning"
        >Select at most nine projects.</n-alert
      >
      <JiraDraftPreflightPanel
        v-if="preflightResult"
        :connected="jira.isJiraConnected"
        :busy="busy"
        :stale="preflightDirty"
        :locked="busy"
        :result="preflightResult"
        :extra-fields="approvalForm.extra_fields"
        @check="decide('check')"
        @update-field="updateEcrField"
      >
        <template #incomplete-guidance
          >Complete the required JIRA fields and approve again.</template
        >
      </JiraDraftPreflightPanel>
      <n-button
        v-if="preflightResult?.effectivity_suggestion"
        :disabled="busy || preflightDirty"
        @click="updateEcrField('customfield_34115', preflightResult.effectivity_suggestion.values)"
      >
        Apply effectivity · {{ preflightResult.effectivity_suggestion.labels.join(', ') }}
      </n-button>
      <n-alert v-if="error" type="error"><ErrorMessage :message="error" /></n-alert>
      <n-text
        >After the last review, AW Center will automatically create a JIRA task and attach the
        original PDF for each approved ECR.</n-text
      >
    </n-space>
    <template #action>
      <n-flex justify="end">
        <n-button type="error" ghost :disabled="busy" @click="decide('reject')">{{
          decisionLabel(false)
        }}</n-button>
        <n-button v-if="!jira.isJiraConnected" @click="emit('reconnect')">Connect to JIRA</n-button>
        <n-button
          v-else
          type="success"
          ghost
          :disabled="!valid"
          :loading="busy"
          @click="decide('approve')"
          >{{ decisionLabel(true) }}</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>

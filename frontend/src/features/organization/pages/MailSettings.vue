<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { showErrorMessage } from '@/shared/services/notify'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useOrganizationData } from '../composables/useOrganizationData'
import { fetchMailSettings, saveMailSettings } from '../api/directory'
import { roleOptions, type IProject } from '../models/orgs'
import {
  previewValues,
  renderPreview,
  validTemplate,
  type MailSettings
} from '../models/administration'

const props = defineProps<{ project: IProject }>()
const { data, error, loading, load } = useOrganizationData(() =>
  fetchMailSettings(props.project.slug)
)
const draft = ref<MailSettings>()
const saving = ref(false)
const template = ref<'normal' | 'overdue'>('normal')
const sample = computed(() => previewValues(props.project.name))
const fields = Object.keys(sample.value)
  .map((key) => '{' + key + '}')
  .join(' · ')
const invalid = computed(
  () =>
    draft.value &&
    (['normal', 'overdue'] as const).find((key) => !validTemplate(draft.value!.config[key]))
)
const modified = computed(() => JSON.stringify(data.value) !== JSON.stringify(draft.value))
function reset() {
  draft.value = structuredClone(data.value)
}
watch(data, reset)
async function save() {
  if (!draft.value || saving.value || invalid.value || !modified.value) return
  saving.value = true
  try {
    data.value = await saveMailSettings(props.project.slug, draft.value)
    window.$message.success('Project email settings saved.')
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e))
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <n-card title="Project email settings">
    <n-alert v-if="error" type="error">
      <ErrorMessage :message="error" />
      <n-button size="small" @click="load">Retry</n-button>
    </n-alert>
    <n-spin v-else-if="loading" aria-label="Loading email settings" />
    <n-form v-else-if="draft" :disabled="saving" @submit.prevent="save">
      <n-grid responsive="self" cols="1 760:2" :x-gap="20">
        <n-form-item-gi label="To roles">
          <n-select
            v-model:value="draft.config.to_roles"
            multiple
            clearable
            :options="roleOptions"
            placeholder="No suggested recipients"
            :input-props="{ 'aria-label': 'To roles' }"
          />
        </n-form-item-gi>
        <n-form-item-gi label="Cc roles">
          <n-select
            v-model:value="draft.config.cc_roles"
            multiple
            clearable
            :options="roleOptions"
            placeholder="No suggested copies"
            :input-props="{ 'aria-label': 'Cc roles' }"
          />
        </n-form-item-gi>
      </n-grid>
      <n-flex vertical size="large">
        <n-radio-group v-model:value="template" aria-label="Email template">
          <n-radio-button value="normal">Normal</n-radio-button>
          <n-radio-button value="overdue">Overdue</n-radio-button>
        </n-radio-group>
        <n-text depth="3">Available fields: {{ fields }}</n-text>
        <n-grid responsive="self" cols="1 760:2" :x-gap="20" :y-gap="12">
          <n-gi>
            <n-form-item label="Subject">
              <n-input
                v-model:value="draft.config[template].subject"
                :maxlength="255"
                :input-props="{ 'aria-label': 'Email subject' }"
                show-count
              />
            </n-form-item>
            <n-form-item label="Message">
              <n-input
                v-model:value="draft.config[template].body"
                type="textarea"
                :maxlength="5000"
                :autosize="{ minRows: 7, maxRows: 18 }"
                :input-props="{ 'aria-label': 'Email message' }"
                show-count
              />
            </n-form-item>
          </n-gi>
          <n-gi>
            <n-card embedded size="small" title="Preview with sample data" class="preview">
              <n-flex vertical size="large">
                <n-text strong>{{ renderPreview(draft.config[template].subject, sample) }}</n-text>
                <n-text>{{ renderPreview(draft.config[template].body, sample) }}</n-text>
              </n-flex>
            </n-card>
          </n-gi>
        </n-grid>
        <n-alert v-if="invalid" type="warning"
          >Check the {{ invalid }} template. Enter a single-line subject and a message using only
          the available fields.</n-alert
        >
        <n-flex justify="end">
          <n-button :disabled="!modified || saving" @click="reset">Reset</n-button>
          <n-button
            attr-type="submit"
            type="primary"
            :disabled="!!invalid || !modified"
            :loading="saving"
            >Save email settings</n-button
          >
        </n-flex>
      </n-flex>
    </n-form>
  </n-card>
</template>
<style scoped>
.preview {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>

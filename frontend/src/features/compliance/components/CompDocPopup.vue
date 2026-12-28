<template>
  <n-modal
    :show="showModal"
    preset="card"
    title="Document Information"
    centered
    class="app-modal app-modal--large"
    :mask-closable="true"
    @update:show="handleVisibilityChange"
  >
    <template #header-extra>
      <n-button
        v-if="popupMode === 'view' && canEdit"
        ghost
        type="warning"
        size="small"
        aria-label="Edit compliance document"
        @click="setUpdateMode"
      >
        <template #icon><Edit24Regular /></template>
      </n-button>
    </template>
    <n-form :ref="bindFormRef" :model="compdoc" :rules="rules">
      <n-flex vertical :size="12">
        <n-alert v-if="conflict" type="warning" title="Review changes before updating">
          <n-table size="small">
            <thead>
              <tr>
                <th>Field</th>
                <th>Opened (v{{ conflict.opened.version }})</th>
                <th>Your draft</th>
                <th>Current (v{{ originalCompdoc.version }})</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th>Document name</th>
                <td>{{ conflict.opened.document_name }}</td>
                <td>{{ conflict.attempted.document_name }}</td>
                <td>{{ originalCompdoc.document_name }}</td>
              </tr>
              <tr>
                <th>Company</th>
                <td>{{ conflict.opened.company || '—' }}</td>
                <td>{{ conflict.attempted.company || '—' }}</td>
                <td>{{ originalCompdoc.company || '—' }}</td>
              </tr>
              <tr>
                <th>Target date</th>
                <td>{{ formatTurkishDate(conflict.opened.target_date) }}</td>
                <td>{{ formatTurkishDate(conflict.attempted.target_date) }}</td>
                <td>{{ formatTurkishDate(originalCompdoc.target_date) }}</td>
              </tr>
            </tbody>
          </n-table>
        </n-alert>
        <CompDocIdentityFields
          :compdoc="compdoc"
          :original="originalCompdoc"
          :readonly="formReadonly"
          :show-number-source="
            canIntegrate && (popupMode === 'new' || !originalCompdoc.cover_page_no)
          "
          :numbering-available="numberingAvailable"
          :number-source="numberSource"
          @update:number-source="numberSource = $event"
        />
        <NumaratorConnectionPrompt
          :required="allocationFailed || numberSource === 'numarator'"
          v-if="
            numberingConfigured &&
            !numberingAvailable &&
            ((popupMode !== 'view' && !originalCompdoc.cover_page_no) || allocationFailed)
          "
          @refresh="loadNumberingOptions(true)"
        />
        <n-form-item v-if="numberSource === 'numarator'" label="Cover page number format">
          <n-select
            v-model:value="numberingFormat"
            :options="numberingFormats.map((code) => ({ label: code, value: code }))"
            :disabled="formReadonly"
            placeholder="Select a Numarator format"
          />
        </n-form-item>
        <n-form-item
          v-if="numberSource === 'numarator' && chooseChapter"
          label="ATA chapter for this number"
          required
        >
          <n-select
            v-model:value="selectedChapter"
            :options="chapters.map((value) => ({ label: value, value }))"
            :disabled="formReadonly"
            aria-label="ATA chapter for this number"
            placeholder="Select one ATA chapter"
          />
        </n-form-item>
        <NumberingContextFields
          v-if="numberSource === 'numarator' && numberingFormat"
          id-prefix="document-context"
          :fields="
            numberingContext.fields.value.filter((field) => !chooseChapter || field.key !== 'ata')
          "
          :values="numberingContext.displayValues.value"
          :loading="numberingContext.loading.value"
          :error="numberingContext.error.value"
          :disabled="formReadonly"
          @update:values="numberingContext.values.value = $event"
          @retry="numberingContext.load"
        />
        <n-alert
          v-if="allocationMessage"
          :type="allocationFailed ? 'error' : 'info'"
          :bordered="true"
          title="Numarator"
        >
          <n-space vertical>
            <span><ErrorMessage :message="allocationMessage" /></span>
            <n-button
              v-if="allocationFailed && canResume"
              size="small"
              :loading="allocationActive"
              @click="retryAllocation"
            >
              {{
                needsCheck
                  ? errorText('Check existing request', 'Mevcut talebi kontrol et')
                  : errorText('Resume existing request', 'Mevcut talebe devam et')
              }}
            </n-button>
          </n-space>
        </n-alert>
        <CompDocReferenceFields
          :compdoc="compdoc"
          :original="originalCompdoc"
          :readonly="formReadonly"
        />
        <CompDocWorkflowFields :compdoc="compdoc" :readonly="formReadonly" />
        <CompDocNotesFields
          :compdoc="compdoc"
          :original="originalCompdoc"
          :readonly="formReadonly"
          :show-change-reason="popupMode === 'update'"
        />
        <CompDocHistory :history="compdoc.history" @open="loadHistory" />
      </n-flex>
    </n-form>
    <template #action>
      <n-button
        v-if="(popupMode === 'new' && canAdd) || (popupMode === 'update' && canEdit)"
        :type="popupMode === 'new' ? 'success' : 'warning'"
        :loading="saving || allocationActive"
        :disabled="
          allocationActive ||
          allocationFailed ||
          (numberSource === 'numarator' && !numberingContext.valid.value)
        "
        @click="save"
      >
        {{
          numberSource === 'numarator'
            ? 'Get number from Numarator'
            : popupMode === 'new'
              ? 'Create'
              : 'Update'
        }}
      </n-button>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatTurkishDate } from '@/shared/utils/time'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { toRef } from 'vue'
import type { FormInst } from 'naive-ui'
import { Edit24Regular } from '@vicons/fluent'
import NumberingContextFields from './NumberingContextFields.vue'
import CompDocHistory from '@/features/compliance/components/CompDocHistory.vue'
import CompDocIdentityFields from '@/features/compliance/components/CompDocIdentityFields.vue'
import CompDocNotesFields from '@/features/compliance/components/CompDocNotesFields.vue'
import CompDocReferenceFields from '@/features/compliance/components/CompDocReferenceFields.vue'
import CompDocWorkflowFields from '@/features/compliance/components/CompDocWorkflowFields.vue'
import { useCompDocEditor } from '@/features/compliance/composables/editor'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import NumaratorConnectionPrompt from './NumaratorConnectionPrompt.vue'

const props = withDefaults(
  defineProps<{ canEdit?: boolean; canAdd?: boolean; canIntegrate?: boolean }>(),
  { canEdit: false, canAdd: false, canIntegrate: false }
)
const {
  compdoc,
  conflict,
  formRef,
  saving,
  confirmLeave,
  formReadonly,
  handleVisibilityChange,
  allocationActive,
  canResume,
  needsCheck,
  allocationFailed,
  allocationMessage,
  loadHistory,
  loadNumberingOptions,
  openModal,
  originalCompdoc,
  popupMode,
  numberingContext,
  chapters,
  chooseChapter,
  selectedChapter,
  numberingAvailable,
  numberingConfigured,
  numberingFormats,
  numberingFormat,
  numberSource,
  rules,
  save,
  retryAllocation,
  setUpdateMode,
  showModal
} = useCompDocEditor(toRef(props, 'canEdit'), toRef(props, 'canAdd'), toRef(props, 'canIntegrate'))

onBeforeRouteLeave(confirmLeave)
onBeforeRouteUpdate((to, from) => to.params.project === from.params.project || confirmLeave())

function bindFormRef(instance: unknown) {
  formRef.value = instance as FormInst | null
}

defineExpose<{ openModal: (value: ICompDoc, mode: string) => void }>({ openModal })
</script>

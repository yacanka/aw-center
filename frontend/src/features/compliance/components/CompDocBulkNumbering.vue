<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, h, toRef } from 'vue'
import { NCheckbox, NSelect, NText, type DataTableColumns } from 'naive-ui'
import { resolvedChapters } from '../models/documentPanels'
import { withCompany } from '../api/compdocWorkspace'
import type { ICompDoc } from '../models/compdocs'
import NumberingContextFields from './NumberingContextFields.vue'
import NumaratorConnectionPrompt from './NumaratorConnectionPrompt.vue'
import { useBulkNumbering } from '../composables/bulkNumbering'

const props = defineProps<{ project: string; canEdit: boolean; documents: ICompDoc[] }>()
const emit = defineEmits<{ updated: [document: unknown] }>()
const state = useBulkNumbering(
  props.project,
  toRef(props, 'canEdit'),
  (document) => emit('updated', document),
  toRef(props, 'documents')
)
const {
  visible,
  loading,
  submitting,
  refreshing,
  started,
  configured,
  available,
  formats,
  format,
  error,
  rows,
  selected,
  completed,
  canSubmit
} = state
const allSelected = computed(
  () => rows.value.length > 0 && selected.value.length === rows.value.length
)
type NumberingRow = (typeof rows.value)[number]
const documentLabel = ({ document }: NumberingRow) =>
  withCompany(document.document_name, document.company)
const columns = computed<DataTableColumns<NumberingRow>>(() => [
  {
    key: 'selection',
    width: 48,
    title: () =>
      h(NCheckbox, {
        checked: allSelected.value,
        indeterminate: selected.value.length > 0 && !allSelected.value,
        disabled: started.value || !props.canEdit,
        'aria-label': 'Select all documents',
        'onUpdate:checked': (checked: boolean) => {
          rows.value.forEach((row) => {
            row.selected = checked
          })
        }
      }),
    render: (row) =>
      h(NCheckbox, {
        checked: row.selected,
        disabled: started.value || !props.canEdit,
        'aria-label': `Select ${documentLabel(row)}`,
        'onUpdate:checked': (checked: boolean) => {
          row.selected = checked
        }
      })
  },
  { title: 'Document Name', key: 'document.document_name', minWidth: 220, render: documentLabel },
  ...(state.usesAta.value
    ? [
        {
          title: 'ATA for number',
          key: 'ata',
          minWidth: 180,
          render: (row: NumberingRow) => {
            const chapters = resolvedChapters(row.document)
            if (chapters.length < 2) return chapters[0] || '—'
            return h(NSelect, {
              value: row.selectedChapter,
              options: chapters.map((value) => ({ label: value, value })),
              disabled: started.value || !row.selected || !props.canEdit,
              'aria-label': `ATA chapter for ${documentLabel(row)}`,
              placeholder: 'Select one ATA chapter',
              'onUpdate:value': (value: string) => {
                row.selectedChapter = value
              }
            })
          }
        }
      ]
    : []),
  ...(state.context.fields.value.some((field) => field.key === 'moc')
    ? [
        {
          title: 'MoC',
          key: 'document.moc',
          width: 90,
          render: (row: NumberingRow) => row.document.moc || '—'
        }
      ]
    : []),
  {
    title: 'Document No',
    key: 'document.document_no',
    minWidth: 180,
    render: (row) => row.document.document_no || '—'
  },
  {
    title: 'Result',
    key: 'result',
    minWidth: 200,
    render: (row) =>
      h(
        NText,
        {
          type: row.error ? 'error' : row.allocation?.status === 'completed' ? 'success' : undefined
        },
        () => h(ErrorMessage, { message: state.status(row) })
      )
  }
])
defineExpose({ open: state.open })
</script>

<template>
  <n-modal
    :show="visible"
    preset="card"
    title="Assign cover page numbers"
    class="app-modal app-modal--large"
    :closable="!submitting"
    :mask-closable="!submitting"
    :close-on-esc="!submitting"
    :aria-busy="loading || submitting"
    @update:show="!$event && state.close()"
  >
    <n-space vertical size="large">
      <n-text depth="3">
        {{ project.toUpperCase() }} · Missing cover page numbers on the current table page
      </n-text>
      <n-flex v-if="loading" align="center" role="status">
        <n-spin size="small" />
        <n-text>Loading number formats…</n-text>
      </n-flex>
      <n-alert v-else-if="error" type="error" :bordered="false" role="alert">
        <n-space vertical>
          <span><ErrorMessage :message="error" /></span>
          <n-button size="small" @click="state.load">Retry loading</n-button>
        </n-space>
      </n-alert>
      <template v-else>
        <n-tag :type="started ? 'success' : 'info'" size="small" :bordered="false" role="status">
          {{
            started
              ? `${completed} of ${selected.length} assigned`
              : `${selected.length} of ${rows.length} documents selected`
          }}
        </n-tag>
        <n-form-item label="Number format" :show-feedback="false">
          <n-select
            v-model:value="format"
            :options="formats.map((value) => ({ label: value, value }))"
            :disabled="started || !available"
            placeholder="Select a format"
            aria-label="Number format"
          />
        </n-form-item>
        <n-text depth="3">
          Applies only to selected documents on the current table page. Existing requests keep their
          original format.
        </n-text>
        <n-text
          v-if="
            selected.length > 1 &&
            state.context.fields.value.some((field) => field.key === 'moc') &&
            !state.context.displayValues.value.moc
          "
        >
          MoC varies or is missing. Review each document below.
        </n-text>
        <NumberingContextFields
          v-if="available && format"
          id-prefix="bulk-context"
          :fields="
            state.context.fields.value.filter(
              (field) =>
                field.key !== 'ata' &&
                (field.key !== 'moc' ||
                  selected.length <= 1 ||
                  Boolean(state.context.displayValues.value.moc))
            )
          "
          :values="state.context.displayValues.value"
          :loading="state.context.loading.value"
          :error="state.context.error.value"
          :disabled="started || !canEdit"
          @update:values="state.context.values.value = $event"
          @retry="state.context.load"
        />
        <NumaratorConnectionPrompt
          required
          v-if="configured && !available"
          @refresh="state.refreshConnection"
        />
        <n-alert v-else-if="!available" type="info" :bordered="false" role="status">
          Numarator is not configured for this project.
        </n-alert>
        <n-empty
          v-else-if="!rows.length"
          description="No active documents on this table page have missing cover page numbers."
        />
        <n-data-table
          v-if="rows.length"
          :columns="columns"
          :data="rows"
          :row-key="(row: NumberingRow) => row.document.id!"
          :pagination="false"
          :max-height="340"
          :scroll-x="state.usesAta.value ? 828 : 648"
          size="small"
          aria-label="Documents to number"
        />
        <n-text v-if="started" depth="3" role="status">
          {{
            submitting
              ? 'Submitting requests…'
              : 'Queued requests continue in the background. Reopen a document to recover an unfinished request.'
          }}
        </n-text>
        <n-text v-else depth="3">
          Each selected document receives its own number. Existing numbers are preserved.
        </n-text>
      </template>
    </n-space>
    <template #footer>
      <n-space justify="end">
        <n-button :disabled="submitting" @click="state.close">Close</n-button>
        <template v-if="!loading && !error">
          <n-button
            v-if="started && completed === selected.length"
            :disabled="submitting || refreshing"
            @click="state.chooseMore"
            >Choose more documents</n-button
          >
          <n-button
            v-if="started"
            :loading="refreshing"
            :disabled="submitting || refreshing"
            @click="state.refresh"
            >Refresh results</n-button
          >
          <n-button
            type="primary"
            :loading="submitting"
            :disabled="!canSubmit"
            @click="state.submit"
          >
            {{
              submitting
                ? 'Submitting…'
                : started
                  ? 'Retry unfinished'
                  : `Assign ${selected.length} numbers`
            }}
          </n-button>
        </template>
      </n-space>
    </template>
  </n-modal>
</template>

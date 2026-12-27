<template>
  <n-card title="Identity" size="small">
    <n-grid responsive="self" item-responsive :x-gap="12" :y-gap="4" :cols="12">
      <n-form-item-gi
        v-if="showNumberSource && numberingAvailable"
        span="12"
        label="Cover page number source"
        class="number-source"
      >
        <n-radio-group
          :value="numberSource"
          name="cover-page-number-source"
          :disabled="readonly"
          @update:value="updateNumberSource"
        >
          <n-radio-button value="manual">Enter manually</n-radio-button>
          <n-radio-button value="numarator">Create with Numarator</n-radio-button>
        </n-radio-group>
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:4" path="panel_assignments" label="Panels">
        <n-select
          :value="assignments.map((item) => item.name)"
          placeholder="Select panels"
          :options="panelOptions"
          :disabled="readonly"
          clearable
          multiple
          filterable
          tag
          :status="changed('panel_assignments')"
          @update:value="selectPanels"
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:5" path="document_name" label="Document Name">
        <n-input
          v-model:value="compdoc.document_name"
          :input-props="{ 'aria-label': 'Document Name' }"
          maxlength="256"
          :readonly="readonly"
          :status="changed('document_name')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:3" path="company" label="Company">
        <n-input
          v-model:value="compdoc.company"
          :input-props="{ 'aria-label': 'Company' }"
          maxlength="128"
          placeholder="Issuing company"
          :readonly="readonly"
          :status="changed('company')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi
        v-for="assignment in assignments"
        :key="assignment.name"
        span="0:12 700:6"
        :label="`ATA chapters · ${assignment.name}`"
      >
        <n-select
          :value="assignment.ata_chapters"
          :aria-label="`ATA chapters for ${assignment.name}`"
          placeholder="Select ATA chapters"
          :options="ataOptions(assignment)"
          multiple
          filterable
          clearable
          :disabled="readonly"
          @update:value="selectChapters(assignment, $event)"
        />
      </n-form-item-gi>
      <n-form-item-gi
        v-if="original.unassigned_ata_chapters?.length || compdoc.unassigned_ata_chapters?.length"
        span="12"
        label="Unassigned ATA chapters"
      >
        <n-select
          :value="compdoc.unassigned_ata_chapters || []"
          aria-label="Unassigned ATA chapters"
          :options="unassignedOptions"
          multiple
          filterable
          clearable
          :disabled="readonly"
          @update:value="compdoc.unassigned_ata_chapters = $event"
        />
        <template v-if="!readonly" #feedback
          >Select a chapter under its panel to assign it, or remove an incorrect code.</template
        >
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:5" path="signature_panel" label="Signature Panel">
        <n-select
          v-model:value="compdoc.signature_panel"
          :options="store.getSignaturePanelOptions"
          multiple
          max-tag-count="responsive"
          :disabled="readonly"
          :status="arrayChanged ? 'warning' : ''"
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:5" path="cover_page_no" label="Cover Page No">
        <n-input
          v-model:value="compdoc.cover_page_no"
          maxlength="32"
          :readonly="readonly || numberSource === 'numarator'"
          :placeholder="numberSource === 'numarator' ? 'Assigned after save' : undefined"
          :status="changed('cover_page_no')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:2" path="cover_page_issue" label="Issue">
        <n-input
          v-model:value="compdoc.cover_page_issue"
          maxlength="255"
          :readonly="readonly"
          :status="changed('cover_page_issue')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
    </n-grid>
    <n-text
      v-if="
        !readonly &&
        original.id &&
        compdoc.cover_page_no.trim() &&
        compdoc.cover_page_no.trim() !== original.cover_page_no.trim()
      "
      depth="3"
    >
      An existing cover keeps its own issue. Save the link first to edit that issue.
    </n-text>
  </n-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ICompDoc, PanelAssignment } from '@/features/compliance/models/compdocs'
import { documentPanels } from '../models/documentPanels'
import { panelChapters } from '../api/compdocOptions'
import { useCompdocController } from '@/features/compliance/composables/compdocController'
import { checkArrayEquals } from '@/shared/utils/array'

const props = defineProps<{
  compdoc: ICompDoc
  original: ICompDoc
  readonly: boolean
  showNumberSource?: boolean
  numberingAvailable?: boolean
  numberSource?: 'manual' | 'numarator'
}>()
const emit = defineEmits<{
  'update:numberSource': [value: 'manual' | 'numarator']
}>()
const store = useCompdocController()
const assignments = computed(() => documentPanels(props.compdoc))
const panelOptions = computed(() => {
  return options([
    ...store.getPanels.map((panel) => panel.name),
    ...assignments.value.map((item) => item.name)
  ])
})
const unassignedOptions = computed(() => {
  const assigned = new Set(assignments.value.flatMap((item) => item.ata_chapters))
  return options(
    [
      ...(props.original.unassigned_ata_chapters || []),
      ...(props.compdoc.unassigned_ata_chapters || [])
    ].filter((ata) => !assigned.has(ata))
  )
})
function options(values: string[]) {
  return [...new Set(values)]
    .sort((a, b) => a.localeCompare(b))
    .map((value) => ({ label: value, value }))
}
function ataOptions(assignment: PanelAssignment) {
  return options([
    ...store.getPanels.filter((panel) => panel.name === assignment.name).flatMap(panelChapters),
    ...assignment.ata_chapters
  ])
}
const arrayChanged = computed(
  () => !checkArrayEquals(props.original.signature_panel, props.compdoc.signature_panel)
)
function changed(field: keyof ICompDoc): '' | 'warning' {
  return JSON.stringify(props.original[field]) === JSON.stringify(props.compdoc[field])
    ? ''
    : 'warning'
}

function singleChapter(name: string) {
  const chapters = [
    ...new Set(
      store.getPanels
        .filter((item) => item.name === name)
        .flatMap(panelChapters)
        .filter(Boolean)
    )
  ]
  return chapters.length === 1 && !props.compdoc.unassigned_ata_chapters?.includes(chapters[0])
    ? chapters
    : []
}

function selectPanels(names: string[]): void {
  props.compdoc.panel_assignments = [
    ...new Set(names.map((name) => name.trim()).filter(Boolean))
  ].map(
    (name) =>
      assignments.value.find((item) => item.name === name) ?? {
        panel: store.getPanels.find((panel) => panel.name === name)?.id ?? null,
        name,
        ata_chapters: singleChapter(name)
      }
  )
}

function selectChapters(assignment: PanelAssignment, chapters: string[]): void {
  props.compdoc.panel_assignments = assignments.value.map((item) =>
    item.name === assignment.name ? { ...item, ata_chapters: chapters } : item
  )
  props.compdoc.unassigned_ata_chapters = (props.compdoc.unassigned_ata_chapters || []).filter(
    (ata) => !chapters.includes(ata)
  )
}

function updateNumberSource(value: 'manual' | 'numarator'): void {
  emit('update:numberSource', value)
}
</script>

<style scoped>
.number-source :deep(.n-form-item-blank) {
  border-top: 1px solid var(--n-border-color);
  padding-top: 10px;
}
</style>

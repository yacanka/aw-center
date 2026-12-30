<template>
  <n-card title="Compare">
    <n-space vertical size="large">
      <n-text depth="3"
        >Compare two versions of a Word, Excel or PDF file. Every content change stays visible, even
        when the match is strong.</n-text
      >
      <div class="comparison-uploads">
        <n-upload
          v-for="side in sides"
          :key="side"
          :ref="
            (node: unknown) => {
              uploads[side] = node as UploadInst | null
            }
          "
          :file-list="lists[side]"
          :max="1"
          :default-upload="false"
          :disabled="busy"
          accept=".docx,.docm,.xlsx,.xlsm,.pdf"
          @change="handleUpload(side, $event)"
        >
          <n-upload-dragger>
            <n-text strong>{{ side === 'first' ? 'Old file' : 'New file' }}</n-text>
            <n-p depth="3">Click or drag a Word, Excel or PDF file here</n-p>
          </n-upload-dragger>
        </n-upload>
      </div>
      <n-alert v-if="fileError" type="error" :bordered="false">{{ fileError }}</n-alert>
      <n-flex v-else-if="family" align="center">
        <n-tag type="info">{{
          family === 'excel' ? 'Excel table' : family === 'word' ? 'Word text' : 'PDF text'
        }}</n-tag>
        <n-text depth="3">{{
          family === 'excel'
            ? 'One selected table per file · formulas are not evaluated'
            : 'Text content only · no OCR, image or layout comparison'
        }}</n-text>
      </n-flex>
      <details>
        <summary>
          Report options · {{ options.output_type === 'excel' ? 'Excel' : 'Word' }} ·
          {{ options.preset }}
        </summary>
        <n-form label-placement="top" :disabled="busy">
          <div class="comparison-settings">
            <n-form-item label="Matching preset">
              <n-select
                :value="options.preset"
                :options="presetOptions"
                @update:value="setPreset"
              />
            </n-form-item>
            <n-form-item label="Report format">
              <n-select v-model:value="options.output_type" :options="outputOptions" />
            </n-form-item>
          </div>
          <n-text depth="3">{{ presetDescription }}</n-text>
          <div v-if="options.preset === 'custom'" class="comparison-settings custom-thresholds">
            <n-form-item label="Strong match threshold (equal ratio)">
              <n-input-number
                :value="options.equal_ratio"
                :min="0.01"
                :max="1"
                :step="0.01"
                @update:value="options.equal_ratio = $event ?? 0"
              />
            </n-form-item>
            <n-form-item label="Possible match threshold (weak equal ratio)">
              <n-input-number
                :value="options.weak_equal_ratio"
                :min="0.01"
                :max="1"
                :step="0.01"
                @update:value="options.weak_equal_ratio = $event ?? 0"
              />
            </n-form-item>
          </div>
          <n-alert v-if="!validOptions" type="error"
            >Use 0 &lt; possible threshold ≤ strong threshold ≤ 1.</n-alert
          >
          <n-p depth="3"
            >{{ options.equal_ratio }} strong / {{ options.weak_equal_ratio }} possible. These are
            starting points for matching; they never hide a real difference.</n-p
          >
        </n-form>
      </details>
      <n-alert
        v-if="inspection && (inspection.first.excluded_rows || inspection.second.excluded_rows)"
        type="warning"
      >
        Populated rows excluded before the header · Old {{ inspection.first.excluded_rows }} · New
        {{ inspection.second.excluded_rows }}. Review the headers before continuing.
      </n-alert>
      <n-alert
        v-if="
          inspection && (inspection.first.sheets.length > 1 || inspection.second.sheets.length > 1)
        "
        type="warning"
      >
        More than one worksheet found. Check both selected sheets before comparing.
      </n-alert>
      <n-button v-if="requiresReview" @click="reviewTables">{{
        errorText('Review matches', 'Eşleşmeleri incele')
      }}</n-button>
      <details v-if="inspection" ref="matching" :open="job?.kind === 'comparison.inspect' || dirty">
        <summary>
          Table matching · {{ inspection.first.selected.sheet }} /
          {{ inspection.second.selected.sheet }}
        </summary>
        <ExcelMatching
          :inspection="inspection"
          :selection="selection"
          :disabled="busy"
          @update="updateSelection"
        />
      </details>
      <n-alert v-if="dirty" type="info" :bordered="false"
        >The updated settings will be checked before comparing.</n-alert
      >
      <n-text
        v-if="!fileError && (!first || !second) && !inspection && !job"
        depth="3"
        role="status"
      >
        {{
          first
            ? 'Select the new file.'
            : second
              ? 'Select the old file.'
              : 'Select the old and new files to compare.'
        }}
      </n-text>
      <n-flex justify="end">
        <n-button
          v-if="
            family === 'excel' &&
            (dirty ||
              errorCode === 'COMPARE_INSPECTION_REQUIRED' ||
              job?.status === 'failed' ||
              job?.status === 'cancelled')
          "
          :disabled="!canInspect"
          :loading="loadingInspection"
          @click="inspect"
        >
          {{ errorText('Inspect again', 'Tabloları yeniden incele') }}
        </n-button>
        <n-button type="primary" :disabled="!canCompare" :loading="queueing" @click="compare"
          >Compare and download</n-button
        >
      </n-flex>
      <n-alert v-if="error || errorMessage" type="error" :bordered="false">
        <ErrorMessage :message="error || errorMessage" />
        <n-button
          v-if="!inspection && job?.kind === 'comparison.inspect' && job.status === 'succeeded'"
          size="small"
          :disabled="busy"
          @click="retryInspection"
          >Reload inspection</n-button
        >
      </n-alert>
      <PageJobStatus
        :job="displayJob"
        :cancelling="cancelling"
        :downloading="downloading"
        download-label="Download report"
        @cancel="cancel"
        @download="download"
        @open="openJobCenter"
      />
      <n-button
        v-if="replacementSide"
        type="primary"
        :disabled="busy"
        @click="replaceInput(replacementSide)"
      >
        {{
          replacementSide === 'first'
            ? errorText('Replace old file', 'Eski dosyayı değiştir')
            : errorText('Replace new file', 'Yeni dosyayı değiştir')
        }}
      </n-button>
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, nextTick, ref, watch } from 'vue'
import type { UploadFileInfo, UploadInst } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
import { selectedUploadFile } from '@/shared/utils/uploads'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import ExcelMatching from '@/features/tools/components/compare/ExcelMatching.vue'
import { useComparison } from '@/features/tools/composables/useComparison'
const sides = ['first', 'second'] as const
type Side = (typeof sides)[number]
const uploads: Partial<Record<Side, UploadInst | null>> = {}
const lists = ref<Record<Side, UploadFileInfo[]>>({ first: [], second: [] })
const matching = ref<HTMLDetailsElement>()
const {
  family,
  first,
  second,
  fileError,
  options,
  presets,
  inspection,
  selection,
  queueing,
  loadingInspection,
  error,
  errorCode,
  replacementSide,
  requiresReview,
  dirty,
  busy,
  canInspect,
  canCompare,
  validOptions,
  setFile,
  setPreset,
  updateSelection,
  inspect,
  compare,
  retryInspection,
  job,
  cancelling,
  downloading,
  errorMessage,
  cancel,
  download,
  openJobCenter
} = useComparison()
// Wait for both Excel files and the matching presets. Later setting changes stay deliberate.
watch([first, second, presets, validOptions], () => {
  if (first.value && second.value && !inspection.value && canInspect.value) void inspect()
})
const presetOptions = computed(() => [
  ...presets.value.map((item) => ({ label: item.label, value: item.id })),
  { label: 'Custom', value: 'custom' }
])
const presetDescription = computed(
  () =>
    presets.value.find((item) => item.id === options.value.preset)?.description ||
    'Choose the two matching thresholds below.'
)
const outputOptions = [
  { label: 'Word report (.docx) — marked changes for reading', value: 'word' },
  { label: 'Excel report (.xlsx) — filterable detail', value: 'excel' }
]
// Inspection artifacts power the guidance above; the visible download is the
// user's chosen report, not the internal inspection JSON.
const displayJob = computed(() => {
  const current = job.value
  if (current?.kind !== 'comparison.inspect') return current
  if (inspection.value && current.status === 'succeeded') return null
  return { ...current, download_url: null }
})
function handleUpload(side: 'first' | 'second', value: { fileList: UploadFileInfo[] }) {
  lists.value[side] = value.fileList
  setFile(side, selectedUploadFile(value.fileList, false))
}
async function replaceInput(side: Side) {
  if (busy.value) return
  lists.value[side] = []
  setFile(side, null)
  await nextTick()
  uploads[side]?.openOpenFileDialog()
}
function reviewTables() {
  if (!matching.value) return
  matching.value.open = true
  matching.value.querySelector('summary')?.focus()
}
</script>

<style scoped>
summary {
  cursor: pointer;
  padding-block: 8px;
}
.comparison-uploads,
.comparison-settings {
  display: grid;
  gap: 18px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.comparison-uploads > *,
.comparison-settings > * {
  min-width: 0;
}
.custom-thresholds {
  margin-top: 16px;
}
@media (max-width: 700px) {
  .comparison-uploads,
  .comparison-settings {
    grid-template-columns: 1fr;
  }
}
</style>

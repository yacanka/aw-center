<script setup lang="ts">
import { computed, ref } from 'vue'
import { NAlert } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
import type { ImportWarning } from '../api/compdocImports'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'

const corrections: Record<string, string> = {
  IMPORT_ATA_LEADING_ZERO: 'Add a leading zero to the three-digit ATA chapter.',
  IMPORT_EMPTY_LINES_REMOVED:
    'Remove the following empty lines from each field (line numbers start at 1).'
}

const descriptions: Record<string, string> = {
  ...corrections,
  IMPORT_ATA_UNASSIGNED: 'Document accepted. The listed ATA chapters have no panel assignment.',
  IMPORT_SHARED_COVER_NUMBER: 'This cover page number appears on multiple source rows.',
  IMPORT_SHARED_COVER_IMPACT:
    'Changing the shared cover issue increments this linked document’s version.'
}

const props = defineProps<{ warnings?: ImportWarning[]; count?: number; preview?: boolean }>()
const proposed = computed(() =>
  props.preview
    ? (props.warnings ?? []).filter((warning) => Object.hasOwn(corrections, warning.code))
    : []
)
const remaining = computed(() =>
  !props.preview
    ? props.warnings
    : props.warnings?.filter((warning) => !Object.hasOwn(corrections, warning.code))
)
const total = computed(() => (props.count ?? props.warnings?.length ?? 0) - proposed.value.length)
const expanded = ref(false)
function toggle(event: Event) {
  expanded.value = (event.currentTarget as HTMLDetailsElement).open
}
</script>

<template>
  <n-alert
    v-if="proposed.length"
    type="info"
    class="import-warnings"
    :title="
      errorText(
        `Proposed corrections (${proposed.length})`,
        `Önerilen düzeltmeler (${proposed.length})`
      )
    "
  >
    {{
      errorText(
        'Confirm the import to apply these corrections to accepted documents. The source stays unchanged.',
        'Kabul edilen dokümanlara bu düzeltmeleri uygulamak için aktarımı onaylayın. Kaynak değişmez.'
      )
    }}
    <ul>
      <li v-for="(item, index) in proposed" :key="index">
        <strong>{{ diagnosticSource(item) }}</strong> ·
        {{
          item.code === 'IMPORT_ATA_LEADING_ZERO'
            ? errorText(corrections[item.code], 'Üç rakamlı ATA kodunun başına sıfır ekle.')
            : errorText(
                corrections[item.code],
                'Her alanda belirtilen boş satırları kaldır. Satır numaraları 1’den başlar.'
              )
        }}
        <div v-for="detail in diagnosticDetails(item)" :key="detail">{{ detail }}</div>
      </li>
    </ul>
  </n-alert>
  <details v-if="total" class="import-warnings" @toggle="toggle">
    <summary>
      Import warnings ({{ total }})<span
        v-if="remaining?.some((warning) => warning.code === 'IMPORT_SHARED_COVER_IMPACT')"
      >
        · Shared cover changes affect linked documents</span
      >
    </summary>
    <p v-if="(remaining?.length || 0) < total">
      Showing {{ remaining?.length || 0 }} of {{ total }} warnings.
    </p>
    <ul v-if="expanded">
      <li v-for="(warning, index) in remaining" :key="index">
        <strong>{{ diagnosticSource(warning) }}</strong> ·
        {{ descriptions[warning.code] || warning.code }}
        <div v-if="warning.company">{{ diagnosticDocument(warning) }}</div>
        <div v-for="detail in diagnosticDetails(warning)" :key="detail">{{ detail }}</div>
      </li>
    </ul>
  </details>
</template>

<style scoped>
.import-warnings {
  margin-block: 12px;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
  font-weight: 600;
}
ul {
  padding-inline-start: 1.5rem;
  max-block-size: 18rem;
  overflow-y: auto;
}
</style>

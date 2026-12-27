<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ImportWarning } from '../api/compdocImports'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'

const descriptions: Record<string, string> = {
  IMPORT_ATA_UNASSIGNED: 'Document accepted. The listed ATA chapters have no panel assignment.',
  IMPORT_SHARED_COVER_NUMBER: 'This cover page number appears on multiple source rows.',
  IMPORT_SHARED_COVER_IMPACT:
    'Changing the shared cover issue increments this linked document’s version.'
}

const props = defineProps<{ warnings?: ImportWarning[]; count?: number }>()
const total = computed(() => props.count ?? props.warnings?.length ?? 0)
const expanded = ref(false)
function toggle(event: Event) {
  expanded.value = (event.currentTarget as HTMLDetailsElement).open
}
</script>

<template>
  <details v-if="total" class="import-warnings" @toggle="toggle">
    <summary>
      Import warnings ({{ total }})<span
        v-if="warnings?.some((warning) => warning.code === 'IMPORT_SHARED_COVER_IMPACT')"
      >
        · Shared cover changes affect linked documents</span
      >
    </summary>
    <p v-if="(warnings?.length || 0) < total">
      Showing {{ warnings?.length || 0 }} of {{ total }} warnings.
    </p>
    <ul v-if="expanded">
      <li v-for="(warning, index) in warnings" :key="index">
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

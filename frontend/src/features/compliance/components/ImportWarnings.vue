<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ImportWarning } from '../api/compdocImports'

const props = defineProps<{ warnings?: ImportWarning[]; count?: number }>()
const total = computed(() => props.count ?? props.warnings?.length ?? 0)
const expanded = ref(false)
function toggle(event: Event) {
  expanded.value = (event.currentTarget as HTMLDetailsElement).open
}
</script>

<template>
  <details v-if="total" class="import-warnings" @toggle="toggle">
    <summary>Accepted row warnings ({{ total }})</summary>
    <p v-if="(warnings?.length || 0) < total">
      Showing {{ warnings?.length || 0 }} of {{ total }} warnings.
    </p>
    <ul v-if="expanded">
      <li v-for="(warning, index) in warnings" :key="index">
        <strong>Row {{ warning.row }}</strong> ·
        {{
          warning.code === 'IMPORT_ATA_UNASSIGNED'
            ? 'Row accepted. The listed ATA chapters have no panel assignment.'
            : warning.code
        }}
        <div v-for="(value, field) in warning.fields" :key="field">
          {{ field === 'ata' ? 'ATA' : field }}:
          {{ Array.isArray(value) ? value.join(', ') : value }}
        </div>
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

<script setup lang="ts">
import { NAlert, NCollapse, NCollapseItem, NSpace, NTag } from 'naive-ui'
import type { ImportCounts, ImportPreview } from '../api/compdocImports'
import ImportSkipped from './ImportSkipped.vue'
import ImportWarnings from './ImportWarnings.vue'

defineProps<{
  preview: ImportCounts & Partial<ImportPreview>
}>()
</script>

<template>
  <n-space style="margin: 12px 0">
    <n-tag>Source rows: {{ preview.total_rows }}</n-tag>
    <n-tag type="success">Documents to create: {{ preview.created_count }}</n-tag>
    <n-tag type="warning">Documents to update: {{ preview.updated_count }}</n-tag>
    <n-tag>Unchanged documents: {{ preview.unchanged_count }}</n-tag>
    <n-tag :type="preview.rejected_count ? 'error' : 'default'"
      >Rejected groups: {{ preview.rejected_count }}</n-tag
    >
  </n-space>
  <ImportSkipped v-if="preview" :result="preview" />
  <ImportWarnings preview :warnings="preview.warnings" :count="preview.warning_count" />
  <n-collapse class="import-notices">
    <n-collapse-item
      v-if="preview.unmapped_columns?.length"
      name="unmapped"
      title="There are unmapped columns"
    >
      <n-alert type="warning" :bordered="false">
        <ul>
          <li v-for="column in preview.unmapped_columns" :key="column">{{ column }}</li>
        </ul>
      </n-alert>
    </n-collapse-item>
    <n-collapse-item
      v-if="preview.status_changes?.length"
      name="statuses"
      title="New project statuses"
    >
      <n-alert type="info" :bordered="false">
        <ul>
          <li v-for="status in preview.status_changes" :key="status.value">{{ status.label }}</li>
        </ul>
      </n-alert>
    </n-collapse-item>
    <n-collapse-item
      v-if="preview.panel_changes?.length"
      name="panels"
      title="Project panel changes"
    >
      <n-alert type="info" :bordered="false">
        <ul>
          <li v-for="change in preview.panel_changes" :key="`${change.ata}:${change.new_name}`">
            {{ change.action === 'create' ? 'Create' : 'Update' }}
            {{ change.ata || 'ATA not specified' }}:
            {{ change.old_name ? `${change.old_name} → ` : '' }}{{ change.new_name }}
          </li>
        </ul>
      </n-alert>
    </n-collapse-item>
  </n-collapse>
</template>

<style scoped>
.import-notices {
  margin: 12px 0;
}
ul {
  margin: 0;
  padding-left: 20px;
  overflow-wrap: anywhere;
}
</style>

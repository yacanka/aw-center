<script setup lang="ts">
import { NAlert, NCollapse, NCollapseItem, NText, useThemeVars } from 'naive-ui'
import type { ImportCounts, ImportPreview } from '../api/compdocImports'
import { errorText as tr } from '@/shared/api/errorLanguage'
import ImportSkipped from './ImportSkipped.vue'
import ImportWarnings from './ImportWarnings.vue'

const theme = useThemeVars()
defineProps<{
  preview: ImportCounts & Partial<ImportPreview>
}>()
</script>

<template>
  <div>
    <n-text depth="3">{{ tr('Source rows: ', 'Kaynak satırları: ') + preview.total_rows }}</n-text>
    <div class="import-summary">
      <div>
        {{ tr('Documents to create: ', 'Yeni: ')
        }}<n-text type="success" strong>{{ preview.created_count }}</n-text>
      </div>
      <div>
        {{ tr('Documents to update: ', 'Güncellenecek: ')
        }}<n-text type="info" strong>{{ preview.updated_count }}</n-text>
      </div>
      <div>
        {{ tr('Unchanged documents: ', 'Değişmeyecek: ')
        }}<n-text strong>{{ preview.unchanged_count }}</n-text>
      </div>
      <div>
        {{ tr('Rejected groups: ', 'Reddedilen grup: ')
        }}<n-text :type="preview.rejected_count ? 'error' : 'default'" strong>{{
          preview.rejected_count
        }}</n-text>
      </div>
    </div>
  </div>
  <n-alert
    v-if="preview.unknown_status_rows?.length"
    type="info"
    :title="tr('Unknown status', 'Bilinmeyen durum')"
  >
    {{
      tr('Rows ', 'Satırlar ') +
      preview.unknown_status_rows.join(', ') +
      tr(
        ' will use Unknown, including existing documents.',
        ' için mevcut belgeler dahil Bilinmiyor durumu kullanılacak.'
      )
    }}
  </n-alert>
  <ImportSkipped v-if="preview" :result="preview" />
  <ImportWarnings preview :warnings="preview.warnings" :count="preview.warning_count" />
  <n-collapse class="import-notices">
    <n-collapse-item
      v-if="preview.unmapped_columns?.length"
      name="unmapped"
      :title="tr('There are unmapped columns', 'Eşleşmeyen alanlar')"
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
      :title="tr('New project statuses', 'Yeni proje durumları')"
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
      :title="tr('Project panel changes', 'Panel değişiklikleri')"
    >
      <n-alert type="info" :bordered="false">
        <ul>
          <li v-for="change in preview.panel_changes" :key="`${change.ata}:${change.new_name}`">
            {{ change.action === 'create' ? tr('Create', 'Oluştur') : tr('Update', 'Güncelle') }}
            {{ change.ata || tr('ATA not specified', 'ATA belirtilmedi') }}:
            {{ change.old_name ? `${change.old_name} → ` : '' }}{{ change.new_name }}
          </li>
        </ul>
      </n-alert>
    </n-collapse-item>
  </n-collapse>
</template>

<style scoped>
.import-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-top: 8px;
  border: 1px solid v-bind('theme.borderColor');
  border-radius: v-bind('theme.borderRadius');
}
.import-summary > div {
  display: flex;
  flex-direction: column-reverse;
  text-align: center;
  align-items: center;
  padding: 12px 6px;
  overflow-wrap: anywhere;
}
.import-summary > div + div {
  border-inline-start: 1px solid v-bind('theme.borderColor');
}
.import-summary .n-text {
  font-size: v-bind('theme.fontSizeHuge');
  font-variant-numeric: tabular-nums;
}
@media (max-width: 680px) {
  .import-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .import-summary > div:nth-child(3) {
    border-inline-start: none;
  }
  .import-summary > div:nth-child(n + 3) {
    border-top: 1px solid v-bind('theme.borderColor');
  }
}
ul {
  margin: 0;
  padding-left: 20px;
  overflow-wrap: anywhere;
}
</style>

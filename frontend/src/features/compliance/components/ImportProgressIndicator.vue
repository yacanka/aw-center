<template>
  <n-space v-if="progress" vertical size="small">
    <n-text role="status">{{ labels[progress.phase] }}</n-text>
    <n-progress
      type="line"
      :aria-label="tr('Import progress', 'Aktarım ilerlemesi')"
      :percentage="progress.percentage"
      :processing="progress.phase !== 'complete' && progress.phase !== 'failed'"
      :status="progress.phase === 'failed' ? 'error' : 'default'"
    />
    <n-text v-if="progress.total" depth="3">
      {{ progress.processed }} / {{ progress.total }} {{ tr('documents', 'belge') }}
    </n-text>
  </n-space>
</template>

<script setup lang="ts">
import { errorText as tr } from '@/shared/api/errorLanguage'
import { NProgress, NSpace, NText } from 'naive-ui'
import type { ImportProgress } from '../api/compdocImports'

defineProps<{ progress: ImportProgress | null }>()

const labels: Record<ImportProgress['phase'], string> = {
  uploading: tr('Uploading Excel file…', 'Excel dosyası yükleniyor…'),
  reading: tr('Reading import data…', 'Veriler okunuyor…'),
  matching: tr('Matching documents…', 'Belgeler eşleştiriliyor…'),
  validating: tr('Validating documents…', 'Belgeler doğrulanıyor…'),
  checking: tr('Checking panels and covers…', 'Paneller ve kapaklar kontrol ediliyor…'),
  saving: tr('Saving documents…', 'Belgeler kaydediliyor…'),
  finalizing: tr('Finalizing import…', 'Aktarım sonlandırılıyor…'),
  complete: tr('Processing complete.', 'İşlem tamamlandı.'),
  failed: tr('Processing failed.', 'İşlem başarısız oldu.'),
  doors_queued: tr('Waiting for the DOORS worker…', 'DOORS işçisi bekleniyor…'),
  doors_export: tr('Reading the DOORS module…', 'DOORS modülü okunuyor…'),
  doors_fields: tr('Loading DOORS fields…', 'DOORS alanları yükleniyor…')
}
</script>

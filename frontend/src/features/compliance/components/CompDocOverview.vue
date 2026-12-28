<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { useRouter } from 'vue-router'
import { Edit24Regular, Eye24Regular } from '@vicons/fluent'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { workflowHolder } from '../api/compdocStatus'
import { joinCompdocValues } from '@/features/compliance/api/compdocWorkspace'
import { useCompdocController } from '@/features/compliance/composables/compdocController'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import { documentPanels } from '../models/documentPanels'

const props = defineProps<{ document: ICompDoc; canEdit: boolean }>()
const store = useCompdocController()
const isNarrow = useMediaQuery('(max-width: 640px)')
const emit = defineEmits<{
  view: []
  edit: []
}>()

const router = useRouter()
async function copyLink() {
  const href = router.resolve({
    name: 'compdocs',
    params: { project: store.getProjectName },
    query: { document: props.document.id }
  }).href
  try {
    await navigator.clipboard.writeText(new URL(href, window.location.href).href)
    window.$message.success('Document link copied.')
  } catch {
    window.$message.error(
      errorText(
        'The document link could not be copied. Open the document and copy its address.',
        'Belge bağlantısı kopyalanamadı. Belgeyi açıp adresini kopyalayın.'
      )
    )
  }
}
</script>

<template>
  <section class="workspace-section">
    <n-flex class="workspace-actions">
      <n-button type="primary" @click="emit('view')">
        <template #icon><Eye24Regular /></template>
        Full details
      </n-button>
      <n-button v-if="canEdit" @click="emit('edit')">
        <template #icon><Edit24Regular /></template>
        Edit
      </n-button>
      <n-button @click="copyLink">Copy document link</n-button>
    </n-flex>
  </section>
  <section class="workspace-section">
    <n-text strong>Document identity</n-text>
    <n-descriptions label-placement="top" :column="isNarrow ? 1 : 2" bordered size="small">
      <n-descriptions-item label="Panels and ATA chapters">
        <div v-for="assignment in documentPanels(document)" :key="assignment.name">
          {{ assignment.name }} · {{ assignment.ata_chapters.join(', ') || 'ATA not specified' }}
        </div>
        <span v-if="!documentPanels(document).length">Not assigned</span>
      </n-descriptions-item>
      <n-descriptions-item
        v-if="document.unassigned_ata_chapters?.length"
        label="Unassigned ATA chapters"
      >
        {{ document.unassigned_ata_chapters.join(', ') }}
      </n-descriptions-item>
      <n-descriptions-item label="Cover page">
        {{ joinCompdocValues([document.cover_page_no, document.cover_page_issue]) }}
      </n-descriptions-item>
      <n-descriptions-item label="Document No">
        {{ document.document_no || '—' }}
      </n-descriptions-item>
      <n-descriptions-item label="Document Issue">
        {{ document.document_issue || '—' }}
      </n-descriptions-item>
      <n-descriptions-item label="Company">
        {{ document.company || '—' }}
      </n-descriptions-item>
      <n-descriptions-item :label="errorText('Current holder', 'Doküman kimde')">
        {{ workflowHolder(document.status || 'unknown') }}
      </n-descriptions-item>
      <n-descriptions-item label="Responsible">
        <div class="responsible-list">{{ document.responsible || 'Not assigned' }}</div>
      </n-descriptions-item>
      <n-descriptions-item label="Signature panels" :span="isNarrow ? 1 : 2">
        {{ joinCompdocValues(document.signature_panel) }}
      </n-descriptions-item>
    </n-descriptions>
  </section>
  <section class="workspace-section">
    <n-text strong>Requirements</n-text>
    <n-flex v-if="document.requirements.length" class="workspace-tags">
      <n-tag v-for="requirement in document.requirements" :key="requirement" size="small">
        {{ requirement }}
      </n-tag>
    </n-flex>
    <n-text v-else depth="3">No linked requirements.</n-text>
  </section>
  <section v-if="document.notes" class="workspace-section">
    <n-text strong>Notes</n-text>
    <n-card size="small" embedded>{{ document.notes }}</n-card>
  </section>
</template>

<style scoped>
.responsible-list {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>

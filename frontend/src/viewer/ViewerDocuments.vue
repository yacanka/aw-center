<script setup lang="ts">
import { computed, h, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInput, NModal, type DataTableColumns } from 'naive-ui'
import { compdocDashboardFilters } from '@/features/compliance/api/compdocQuickFilters'
import { workflowHolder } from '@/features/compliance/api/compdocStatus'
import CompDocStatusTag from '@/features/compliance/components/CompDocStatusTag.vue'
import CertificationEmptyState from '@/features/compliance/components/CertificationEmptyState.vue'
import {
  deliveryFilterLabel,
  humanizeCompdocStatus
} from '@/features/compliance/api/compdocWorkspace'
import { formatApiError } from '@/shared/api/apiError'
import { formatTurkishDate } from '@/shared/utils/time'
import type { ViewerDocument } from './api'
import { matchesViewerDashboardSlice } from './dashboardSlice'

const props = defineProps<{
  project: string
  loadDocuments: (
    project: string,
    signal: AbortSignal,
    refresh: boolean
  ) => Promise<ViewerDocument[]>
}>()
const route = useRoute()
const router = useRouter()
const documents = shallowRef<ViewerDocument[]>([])
const search = ref('')
const companyFilter = ref('')
const loading = ref(false)
const error = ref('')
const revision = ref(0)
watch(
  [() => props.project, revision],
  async ([project, refresh], previous, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    if (project !== previous?.[0]) {
      documents.value = []
      search.value = ''
      companyFilter.value = ''
    }
    loading.value = true
    error.value = ''
    try {
      const rows = await props.loadDocuments(
        project,
        controller.signal,
        refresh !== (previous?.[1] ?? 0)
      )
      if (!controller.signal.aborted) documents.value = rows
    } catch (cause) {
      if (!controller.signal.aborted) error.value = formatApiError(cause)
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)

const filters = computed(() => compdocDashboardFilters(route.query))
const scoped = computed(() => {
  const searchText = search.value.trim()
  const term = searchText.toLocaleLowerCase('tr')
  const companyTerm = searchText.toLowerCase()
  const company = companyFilter.value.trim().toLowerCase()
  return documents.value.filter((row) => {
    if (!matchesViewerDashboardSlice(row, filters.value)) return false
    if (!term && !company) return true
    const publisher = row.company.toLowerCase()
    if (company && !publisher.includes(company)) return false
    return (
      !term ||
      publisher.includes(companyTerm) ||
      [row.document_name, row.document_no].some((value) =>
        value?.toLocaleLowerCase('tr').includes(term)
      )
    )
  })
})
const scopeLabels = computed(() => {
  const f = filters.value
  return [
    f.dashboard_risk && `Risk · ${humanizeCompdocStatus(f.dashboard_risk)}`,
    f.dashboard_quality && humanizeCompdocStatus(f.dashboard_quality),
    f.dashboard_delivery && deliveryFilterLabel(f.dashboard_delivery),
    f.dashboard_cat !== undefined && `CAT · ${f.dashboard_cat || 'Unspecified'}`,
    f.dashboard_cover_page_no && `Cover Page · ${f.dashboard_cover_page_no}`,
    f.dashboard_panel && `Panel · ${f.dashboard_panel}`,
    f.dashboard_panel_id &&
      (documents.value
        .flatMap((row) => row.panel_memberships)
        .find((member) => member.id === f.dashboard_panel_id)?.panel ||
        'Unassigned'),
    f.dashboard_ata && `ATA · ${f.dashboard_ata}`
  ].filter(Boolean)
})
const selected = computed(() => documents.value.find((row) => row.id === route.query.document))
const columns: DataTableColumns<ViewerDocument> = [
  {
    title: 'Doküman adı',
    key: 'document_name',
    minWidth: 220,
    render: (row) =>
      h(
        NButton,
        { text: true, type: 'primary', onClick: () => openDocument(row.id) },
        () => row.document_name
      )
  },
  { title: 'Doküman no', key: 'document_no' },
  { title: 'Şirket', key: 'company', minWidth: 140, render: (row) => row.company || '—' },
  {
    title: 'Durum',
    key: 'status',
    minWidth: 180,
    render: (row) => h(CompDocStatusTag, { status: row.status })
  },
  {
    title: 'Doküman kimde',
    key: 'holder',
    minWidth: 130,
    render: (row) => workflowHolder(row.status || 'unknown')
  },
  { title: 'Panel', key: 'panel' },
  { title: 'ATA', key: 'ata' },
  { title: 'CAT', key: 'cat' },
  { title: 'MoC', key: 'moc', render: (row) => displayField(row, 'moc') }
]
const fields: Array<[keyof ViewerDocument, string]> = [
  ['document_no', 'Doküman no'],
  ['company', 'Şirket'],
  ['document_issue', 'Doküman revizyonu'],
  ['status', 'Durum'],
  ['cat', 'CAT'],
  ['moc', 'MoC'],
  ['cover_page_no', 'Kapak numarası'],
  ['cover_page_issue', 'Kapak revizyonu'],
  ['target_date', 'Hedef tarih'],
  ['revised_target_date', 'Revize hedef tarih'],
  ['release_date', 'Yayın tarihi']
]
function displayField(row: ViewerDocument, key: keyof ViewerDocument) {
  const value = row[key]
  if (key.endsWith('_date') && typeof value === 'string') return formatTurkishDate(value)
  if (key === 'moc' && row.moc === 'M') return 'M · Detay bilinmiyor'
  if (key === 'status') return humanizeCompdocStatus(row.status)
  return typeof value === 'string' && value ? value : '—'
}
function openDocument(id: string) {
  void router.push({ query: { ...route.query, document: id } })
}
function closeDocument() {
  void router.replace({ query: { ...route.query, document: undefined } })
}
</script>

<template>
  <n-card size="small" title="Proje dokümanları">
    <template #header-extra
      ><n-button :loading="loading" @click="revision++">{{
        error ? 'Kaynağı yenile' : 'Yenile'
      }}</n-button></template
    >
    <n-alert
      v-if="error"
      type="error"
      :title="documents.length ? 'Son başarılı okumadaki dokümanlar gösteriliyor' : undefined"
      >{{ error }}</n-alert
    >
    <n-alert v-if="route.query.document && !selected && !loading && !error" type="info"
      >Seçilen doküman bu projede bulunamadı.</n-alert
    >
    <n-flex class="tools" align="center">
      <NInput
        size="small"
        v-model:value="search"
        clearable
        placeholder="Ad, numara veya şirket ara"
        :input-props="{ 'aria-label': 'Ad, numara veya şirket ara' }"
      />
      <NInput
        size="small"
        v-model:value="companyFilter"
        clearable
        placeholder="Şirkete göre filtrele"
        :input-props="{ 'aria-label': 'Şirkete göre filtrele' }"
      />
      <n-text>{{ scoped.length }} doküman</n-text>
      <n-tag v-if="scopeLabels.length" closable @close="router.replace({ query: {} })">{{
        scopeLabels.join(' · ')
      }}</n-tag>
    </n-flex>
    <n-data-table
      :data="scoped"
      :theme-overrides="{ emptyPadding: '0' }"
      :columns="columns"
      :loading="loading"
      :row-key="(row: ViewerDocument) => row.id"
      :scroll-x="1110"
      :pagination="{ pageSize: 25 }"
      size="small"
      striped
    >
      <template #empty>
        <CertificationEmptyState
          v-if="!loading && !error"
          :description="documents.length ? 'Filtrelerle eşleşen doküman yok' : 'Henüz doküman yok'"
        />
      </template>
    </n-data-table>
    <NModal
      :show="!!selected"
      preset="card"
      :title="selected?.document_name"
      class="document-modal"
      :style="{ width: 'min(600px, calc(100vw - 24px))' }"
      @update:show="
        (value) => {
          if (!value) closeDocument()
        }
      "
    >
      <dl v-if="selected">
        <dt>Doküman kimde</dt>
        <dd>{{ workflowHolder(selected.status || 'unknown') }}</dd>
        <dt>Panel · ATA</dt>
        <dd>
          <div v-for="member in selected.panel_memberships" :key="member.id">
            {{ member.panel }} · {{ member.atas.join(', ') || '—' }}
          </div>
          <span v-if="!selected.panel_memberships.length">Unassigned</span>
        </dd>
        <template v-if="selected.unassigned_atas.length">
          <dt>Paneli atanmamış ATA</dt>
          <dd>{{ selected.unassigned_atas.join(', ') }}</dd>
        </template>
        <template v-for="[key, label] in fields" :key="key">
          <dt>{{ label }}</dt>
          <dd>{{ displayField(selected, key) }}</dd>
        </template>
      </dl>
    </NModal>
  </n-card>
</template>

<style scoped>
.tools {
  margin: 12px 0;
}
.tools .n-input {
  width: min(100%, 300px);
}
dl {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr);
  gap: 8px 12px;
  margin: 0;
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
  font-weight: 600;
}
</style>

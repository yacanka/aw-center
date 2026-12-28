<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { IssueProvider, IssueSource } from '../api/issueLookup'
import {
  Add24Regular,
  Branch24Regular,
  ChannelAdd24Regular,
  ChartMultiple24Regular,
  ChevronDown20Regular,
  DataBarVertical24Regular,
  DatabaseLink20Regular,
  DocumentArrowDown20Regular,
  History20Regular,
  Settings24Regular
} from '@vicons/fluent'
import { NIcon, type DropdownOption } from 'naive-ui'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'
import { computed, h, ref, watch, type Component } from 'vue'
import CertificationTargetsEditor from './CertificationTargetsEditor.vue'
import CompDocOpenAllocations from '@/features/compliance/components/CompDocOpenAllocations.vue'
import ImportAuditHistory from '@/features/compliance/components/ImportAuditHistory.vue'

const props = defineProps<{
  searchValue: string
  project: string
  canImport: boolean
  canImportDoors: boolean
  canIntegrate: boolean
  canEdit: boolean
  canNumberExisting: boolean
  canExportDoors?: boolean
  exportingExcel?: boolean
  canCreate: boolean
  canOpenAllocations: boolean
  numberingDisabled?: boolean
  canViewAudits: boolean
  count: number
  pageSize: number
  loadingSummary?: boolean
  missingProviders: IssueProvider[]
  checking: boolean
  allowTeamcenter: boolean
  progress: { completed: number; total: number; failed: number }
}>()
const t = useInterfaceText()
const emit = defineEmits<{
  import: []
  importDoors: []
  exportExcel: []
  exportDoors: []
  checkExportAvailability: []
  create: []
  numberMissing: []
  summary: []
  check: [source: IssueSource]
  connect: [provider: IssueProvider]
  settings: []
  pageSize: [value: number]
  search: [value: string]
}>()
const importMenuOpen = ref(false)
const exportMenuOpen = ref(false)
const importHistory = ref<InstanceType<typeof ImportAuditHistory>>()
defineExpose({
  openImportHistory() {
    if (props.canViewAudits) importHistory.value?.openModal()
  }
})
const numberingMenuOpen = ref(false)
const openAllocations = ref<InstanceType<typeof CompDocOpenAllocations>>()
const importOptions = computed<DropdownOption[]>(() => {
  const options: DropdownOption[] = []
  if (props.canImport)
    options.push({ key: 'excel', label: t('Import Excel'), icon: importIcon(ChannelAdd24Regular) })
  if (props.canImportDoors)
    options.push({
      key: 'doors',
      label: t('Import DOORS'),
      icon: importIcon(DatabaseLink20Regular)
    })
  if (props.canViewAudits) {
    if (options.length) options.push({ key: 'history-divider', type: 'divider' })
    options.push({ key: 'history', label: t('Import history'), icon: importIcon(History20Regular) })
  }
  return options
})
const exportOptions = computed<DropdownOption[]>(() => [
  { key: 'excel', label: t('Export Excel'), icon: importIcon(DocumentArrowDown20Regular) },
  ...(props.canExportDoors
    ? [{ key: 'doors', label: t('Export DOORS'), icon: importIcon(DatabaseLink20Regular) }]
    : [])
])
const numberingOptions = computed<DropdownOption[]>(() => {
  const options: DropdownOption[] = []
  if (props.canOpenAllocations)
    options.push({ key: 'unfinished', label: t('Unfinished allocations') })
  if (props.canNumberExisting)
    options.push({
      key: 'assign',
      label: t('Assign missing numbers'),
      disabled: props.numberingDisabled
    })
  return options
})
const search = ref(props.searchValue)
const cancelSearch = useDebouncedSearch([search], () => submitSearch(), { delayMs: 350 })
function submitSearch() {
  cancelSearch()
  const term = search.value.trim()
  if (term !== props.searchValue) emit('search', term)
}
function updateSearch(value: string) {
  search.value = value
  if (!value.trim()) submitSearch()
}
watch(
  () => props.searchValue,
  (value) => {
    search.value = value
    cancelSearch()
  }
)

function importIcon(component: Component) {
  return () => h(NIcon, { component, 'aria-hidden': true })
}

function selectImportAction(key: string) {
  if (key === 'excel') emit('import')
  if (key === 'doors') emit('importDoors')
  if (key === 'history') importHistory.value?.openModal()
}

function setExportMenu(open: boolean) {
  exportMenuOpen.value = open
  if (open) emit('checkExportAvailability')
}

function selectExportAction(key: string) {
  if (key === 'excel') emit('exportExcel')
  if (key === 'doors' && props.canExportDoors) emit('exportDoors')
}

function selectNumberingAction(key: string) {
  if (key === 'unfinished' && props.canOpenAllocations) openAllocations.value?.openModal()
  if (key === 'assign' && props.canNumberExisting && !props.numberingDisabled) emit('numberMissing')
}

function updatePageSize(value: number | null) {
  if (value) emit('pageSize', value)
}
</script>

<template>
  <n-flex justify="space-between" class="toolbar-primary">
    <n-flex>
      <n-dropdown
        v-if="importOptions.length"
        v-model:show="importMenuOpen"
        trigger="click"
        placement="bottom-start"
        :options="importOptions"
        :menu-props="() => ({ role: 'menu', 'aria-label': t('Import') })"
        :node-props="() => ({ role: 'menuitem' })"
        @select="selectImportAction"
      >
        <n-button
          icon-placement="right"
          aria-haspopup="menu"
          :aria-expanded="importMenuOpen"
          @keydown.tab="importMenuOpen = false"
        >
          <template #icon><ChevronDown20Regular aria-hidden="true" /></template>
          {{ t('Import') }}
        </n-button>
      </n-dropdown>
      <n-dropdown
        :show="exportMenuOpen"
        trigger="click"
        placement="bottom-start"
        :options="exportOptions"
        :menu-props="() => ({ role: 'menu', 'aria-label': t('Export') })"
        :node-props="() => ({ role: 'menuitem' })"
        @update:show="setExportMenu"
        @select="selectExportAction"
      >
        <n-button
          icon-placement="right"
          aria-haspopup="menu"
          :aria-expanded="exportMenuOpen"
          :loading="exportingExcel"
          @keydown.tab="exportMenuOpen = false"
        >
          <template #icon><ChevronDown20Regular aria-hidden="true" /></template>
          {{ t('Export') }}
        </n-button>
      </n-dropdown>
      <ImportAuditHistory ref="importHistory" :allowed="canViewAudits" :project="project" />
      <n-button v-if="canCreate" @click="emit('create')">
        <template #icon
          ><n-icon size="24"><Add24Regular /></n-icon
        ></template>
        {{ t('New') }}
      </n-button>
      <n-dropdown
        v-if="numberingOptions.length"
        v-model:show="numberingMenuOpen"
        trigger="click"
        placement="bottom-start"
        :options="numberingOptions"
        :menu-props="() => ({ role: 'menu', 'aria-label': 'Numarator' })"
        :node-props="
          (option: DropdownOption) => ({
            role: 'menuitem',
            'aria-disabled': option.disabled || undefined
          })
        "
        @select="selectNumberingAction"
      >
        <n-button
          icon-placement="right"
          aria-haspopup="menu"
          :aria-expanded="numberingMenuOpen"
          @keydown.tab="numberingMenuOpen = false"
        >
          <template #icon><ChevronDown20Regular aria-hidden="true" /></template>
          Numarator
        </n-button>
      </n-dropdown>
      <CompDocOpenAllocations
        v-if="canOpenAllocations"
        :key="project"
        ref="openAllocations"
        :project="project"
      />
      <CertificationTargetsEditor v-if="canEdit" :key="project" :project="project" />
      <n-button :loading="loadingSummary" @click="emit('summary')">
        <template #icon
          ><n-icon size="24"><DataBarVertical24Regular /></n-icon
        ></template>
        {{ t('Summary') }}
      </n-button>
      <n-dropdown
        trigger="click"
        v-if="canIntegrate"
        :disabled="checking || !allowTeamcenter"
        :options="[
          { key: 'both', label: t('Both sources') },
          { key: 'docproof', label: 'DocProof' },
          { key: 'teamcenter', label: 'Teamcenter' }
        ]"
        @select="(source: IssueSource) => emit('check', source)"
      >
        <n-button
          :loading="checking"
          :disabled="checking"
          @click="!allowTeamcenter && emit('check', 'docproof')"
        >
          <template #icon
            ><n-icon size="24"><Branch24Regular /></n-icon
          ></template>
          {{ t('Check Issues') }}
          <n-icon v-if="allowTeamcenter"><ChevronDown20Regular /></n-icon>
        </n-button>
      </n-dropdown>
      <n-button
        v-for="provider in missingProviders"
        :key="provider"
        :disabled="checking"
        size="small"
        @click="emit('connect', provider)"
      >
        {{ t('Connect') }} · {{ provider === 'docproof' ? 'DocProof' : 'Teamcenter' }}
      </n-button>
      <n-text v-if="checking || progress.total" depth="3" role="status">
        {{ t('Checked') }} {{ progress.completed }}/{{ progress.total }}
        <n-text v-if="progress.failed" type="warning">
          · {{ t('Failed') }} {{ progress.failed }}</n-text
        >
      </n-text>
    </n-flex>
    <n-flex align="center">
      <router-link
        :to="{ name: 'certificationProject', params: { project } }"
        v-slot="{ href, navigate }"
        custom
      >
        <n-button
          tag="a"
          type="primary"
          secondary
          class="project-charts-link"
          :href="href"
          @click="navigate"
        >
          <template #icon><ChartMultiple24Regular aria-hidden="true" /></template>
          {{ t('Project charts') }}
        </n-button>
      </router-link>
    </n-flex>
  </n-flex>
  <n-flex justify="end" class="toolbar-filters">
    <slot name="saved-views" />
    <n-input
      :value="search"
      @update:value="updateSearch"
      clearable
      :placeholder="t('Search documents')"
      :input-props="{ 'aria-label': t('Search documents') }"
      style="width: min(280px, 100%)"
      @keyup.enter="!$event.isComposing && submitSearch()"
    />
    <n-space>
      <strong>{{ t('Page Size') }}:</strong>
      <n-input-number
        :value="pageSize"
        :input-props="{ 'aria-label': t('Page Size') }"
        size="tiny"
        style="width: 56px"
        :show-button="false"
        :min="1"
        :max="200"
        @update:value="updatePageSize"
      />
    </n-space>
    <n-text
      ><strong>{{ t('Total') }}:</strong> {{ count }}</n-text
    >
    <n-button size="tiny" aria-label="Compliance document settings" @click="emit('settings')">
      <template #icon><Settings24Regular /></template>
      {{ t('Settings') }}
    </n-button>
  </n-flex>
</template>

<style scoped>
.toolbar-primary,
.toolbar-filters {
  min-width: 0;
  width: 100%;
}

.toolbar-filters {
  margin: 16px 0 4px;
}

@media (max-width: 640px) {
  .toolbar-primary,
  .toolbar-filters {
    justify-content: flex-start !important;
  }

  .toolbar-filters > :deep(*) {
    max-width: 100%;
  }

  .project-charts-link {
    min-height: 44px;
  }
}
</style>

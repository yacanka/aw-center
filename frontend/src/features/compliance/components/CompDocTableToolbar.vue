<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { ISSUE_PROVIDER_LABELS, type IssueProvider } from '../api/issueLookup'
import {
  Add24Regular,
  ArrowLeft24Regular,
  Calculator20Regular,
  ColumnTriple20Regular,
  Options20Regular,
  Search20Regular,
  Branch24Regular,
  ClipboardCheckmark24Regular,
  ChannelAdd24Regular,
  ChartMultiple24Regular,
  ChevronDown20Regular,
  DatabaseLink20Regular,
  DocumentArrowDown20Regular,
  History20Regular,
  Settings24Regular
} from '@vicons/fluent'
import { NIcon, NNumberAnimation, type DropdownOption } from 'naive-ui'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import { computed, h, ref, watch, type Component } from 'vue'
import CompDocOpenAllocations from '@/features/compliance/components/CompDocOpenAllocations.vue'
import ImportAuditHistory from '@/features/compliance/components/ImportAuditHistory.vue'
import CertificationPageHeader from './CertificationPageHeader.vue'

const props = defineProps<{
  searchValue: string
  project: string
  canImport: boolean
  canImportDoors: boolean
  issueProviders: readonly IssueProvider[]
  canNumberExisting: boolean
  canExportExcel: boolean
  canExportDoors?: boolean
  exportingExcel?: boolean
  canCreate: boolean
  canOpenAllocations: boolean
  numberingDisabled?: boolean
  canViewAudits: boolean
  count: number
  projectLabel: string
  missingProviders: IssueProvider[]
  checking: boolean
  progress: { completed: number; total: number; failed: number }
}>()
const t = useInterfaceText()
const reduceMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
const previousCount = ref(0)
watch(
  () => props.count,
  (_, previous) => (previousCount.value = previous)
)
const emit = defineEmits<{
  import: []
  importDoors: []
  exportExcel: []
  exportDoors: []
  checkExportAvailability: []
  create: []
  numberMissing: []
  check: [provider: IssueProvider]
  quality: []
  connect: [provider: IssueProvider]
  settings: []
  filters: []
  columns: []
  search: [value: string]
}>()
const importMenuOpen = ref(false)
const exportMenuOpen = ref(false)
const issueMenuOpen = ref(false)
const issueOptions = computed(() =>
  props.issueProviders.map((provider) => ({
    key: provider,
    label: ISSUE_PROVIDER_LABELS[provider]
  }))
)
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
  ...(props.canExportExcel
    ? [{ key: 'excel', label: t('Export Excel'), icon: importIcon(DocumentArrowDown20Regular) }]
    : []),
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
  if (key === 'excel' && props.canImport) emit('import')
  if (key === 'doors' && props.canImportDoors) emit('importDoors')
  if (key === 'history') importHistory.value?.openModal()
}

function setExportMenu(open: boolean) {
  exportMenuOpen.value = open
  if (open) emit('checkExportAvailability')
}

function selectExportAction(key: string) {
  if (key === 'excel' && props.canExportExcel) emit('exportExcel')
  if (key === 'doors' && props.canExportDoors) emit('exportDoors')
}

function selectNumberingAction(key: string) {
  if (key === 'unfinished' && props.canOpenAllocations) openAllocations.value?.openModal()
  if (key === 'assign' && props.canNumberExisting && !props.numberingDisabled) emit('numberMissing')
}
</script>
<template>
  <CertificationPageHeader :title="projectLabel + ' · Compliance Docs'">
    <template #title-extra>
      <n-tag class="register-count" round strong :bordered="false">
        <span class="register-count-label" role="status"
          >{{ t('Filtered documents') }}: {{ count }}</span
        >
        <span aria-hidden="true">
          <NNumberAnimation
            :key="`${count}:${reduceMotion}`"
            :from="reduceMotion ? count : previousCount"
            :to="count"
            :duration="450"
            :active="!reduceMotion"
            show-separator
          />
        </span>
      </n-tag>
    </template>
    <router-link
      :to="{ name: 'compdocsHome', query: { view: 'documents', picker: '1' } }"
      custom
      v-slot="{ href, navigate }"
    >
      <n-button
        tag="a"
        tertiary
        :href="href"
        :aria-label="'Select project · ' + projectLabel"
        @click="navigate"
      >
        <template #icon><ArrowLeft24Regular aria-hidden="true" /></template>
        {{ t('Select project') }}
      </n-button>
    </router-link>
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
      v-if="exportOptions.length"
      :show="exportMenuOpen"
      size="medium"
      trigger="click"
      placement="bottom-start"
      :options="exportOptions"
      :menu-props="() => ({ role: 'menu', 'aria-label': t('Export') })"
      :node-props="
        (option: DropdownOption) => ({
          role: 'menuitem',
          title:
            option.key === 'excel' ? t('Export all active documents to Excel') : t('Preview export')
        })
      "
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
    <n-button v-if="canCreate" type="primary" @click="emit('create')">
      <template #icon
        ><n-icon size="24"><Add24Regular /></n-icon
      ></template>
      {{ t('New document') }}
    </n-button>
  </CertificationPageHeader>
  <n-card size="small" class="register-card" :content-style="{ padding: 0 }">
    <div class="register-tools">
      <div class="register-commands">
        <router-link
          :to="{ name: 'certificationProject', params: { project } }"
          v-slot="{ href, navigate }"
          custom
        >
          <n-button tag="a" tertiary size="small" :href="href" @click="navigate">
            <template #icon><ChartMultiple24Regular aria-hidden="true" /></template>
            {{ t('Project Dashboard') }}
          </n-button>
        </router-link>

        <n-dropdown
          v-if="issueOptions.length"
          v-model:show="issueMenuOpen"
          trigger="click"
          :disabled="checking || issueOptions.length === 1"
          :options="issueOptions"
          :menu-props="() => ({ role: 'menu', 'aria-label': t('Check Issues') })"
          :node-props="() => ({ role: 'menuitem' })"
          @select="(provider: IssueProvider) => emit('check', provider)"
        >
          <n-button
            quaternary
            size="small"
            :loading="checking"
            :disabled="checking"
            :aria-haspopup="issueOptions.length > 1 ? 'menu' : undefined"
            :aria-expanded="issueOptions.length > 1 ? issueMenuOpen : undefined"
            @click="
              issueOptions.length === 1 && issueOptions[0] && emit('check', issueOptions[0].key)
            "
            @keydown.tab="issueMenuOpen = false"
          >
            <template #icon
              ><n-icon size="20"><Branch24Regular /></n-icon
            ></template>
            {{ t('Check Issues') }}
            <n-icon v-if="issueOptions.length > 1"><ChevronDown20Regular /></n-icon>
          </n-button>
        </n-dropdown>
        <n-button quaternary size="small" aria-haspopup="dialog" @click="emit('quality')">
          <template #icon
            ><n-icon size="20"><ClipboardCheckmark24Regular /></n-icon
          ></template>
          {{ t('Check Quality') }}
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
            quaternary
            size="small"
            aria-haspopup="menu"
            :aria-expanded="numberingMenuOpen"
            @keydown.tab="numberingMenuOpen = false"
          >
            <template #icon><Calculator20Regular /></template>Numarator
            <n-icon><ChevronDown20Regular /></n-icon>
          </n-button>
        </n-dropdown>
        <CompDocOpenAllocations
          v-if="canOpenAllocations"
          :key="project"
          ref="openAllocations"
          :project="project"
        />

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

        <n-button
          class="register-settings"
          tertiary
          size="small"
          aria-label="Compliance document settings"
          @click="emit('settings')"
        >
          <template #icon><Settings24Regular /></template>{{ t('Settings') }}
        </n-button>
      </div>
      <div class="register-filters">
        <n-input
          size="small"
          :value="search"
          @update:value="updateSearch"
          clearable
          :placeholder="t('Search documents')"
          :input-props="{ 'aria-label': t('Search documents') }"
          class="register-search"
          @keyup.enter="!$event.isComposing && submitSearch()"
          ><template #prefix
            ><n-icon><Search20Regular /></n-icon></template
        ></n-input>

        <slot name="saved-views" />
        <n-flex class="register-filter-actions" :size="8">
          <n-button size="small" @click="emit('filters')" aria-haspopup="dialog"
            ><template #icon><Options20Regular /></template>{{ t('Filters') }}</n-button
          >
          <n-button size="small" @click="emit('columns')" aria-haspopup="dialog"
            ><template #icon><ColumnTriple20Regular /></template>{{ t('Columns') }}</n-button
          >
        </n-flex>
      </div>
    </div>
  </n-card>
</template>
<style scoped>
.register-commands,
.register-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.register-count {
  font-variant-numeric: tabular-nums;
}
.register-count-label {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
.register-card {
  min-width: 0;
  overflow: hidden;
  margin-block-end: 12px;
}
.register-tools {
  display: grid;
  gap: 12px;
  padding: 12px;
}
.register-commands :deep(.n-button__content .n-icon) {
  margin-left: 5px;
}
.register-filter-actions,
.register-settings {
  margin-left: auto;
}
.register-search {
  width: min(320px, 100%);
}
@media (max-width: 760px) {
  .register-commands :deep(.n-button),
  .register-filters :deep(.n-button) {
    min-height: 44px;
  }
  .register-settings,
  .register-filter-actions {
    margin-left: 0;
  }
  .register-search {
    width: 100%;
  }
}
</style>

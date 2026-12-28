<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { IssueProvider, IssueSource } from '../api/issueLookup'
import {
  Add24Regular,
  Airplane20Regular,
  Calculator20Regular,
  ColumnTriple20Regular,
  Options20Regular,
  Search20Regular,
  Branch24Regular,
  ClipboardCheckmark24Regular,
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
  projectLabel: string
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
  quality: []
  connect: [provider: IssueProvider]
  settings: []
  filters: []
  columns: []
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
</script>
<template>
  <header class="register-heading">
    <div class="register-project">
      <n-icon :size="21"><Airplane20Regular /></n-icon> Certification <span>/</span>
      <router-link
        :to="{ name: 'compdocsHome', query: { view: 'documents', picker: '1' } }"
        custom
        v-slot="{ href, navigate }"
      >
        <n-button
          tag="a"
          :href="href"
          @click="navigate"
          :title="projectLabel"
          :aria-label="'Select project · ' + projectLabel"
          icon-placement="right"
        >
          <template #icon><ChevronDown20Regular /></template>
          <n-ellipsis style="max-width: min(42vw, 380px)">{{ projectLabel }}</n-ellipsis>
        </n-button>
      </router-link>
    </div>
    <div class="register-title">
      <h1>
        Compliance Docs <span>{{ count }}</span>
      </h1>
      <n-flex :size="10" class="register-primary">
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
          :node-props="
            (option: DropdownOption) => ({
              role: 'menuitem',
              title: option.key === 'excel' ? t('Export all active documents to Excel') : undefined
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
      </n-flex>
    </div>
  </header>
  <div class="register-tools">
    <div class="register-commands">
      <n-button quaternary :loading="loadingSummary" @click="emit('summary')">
        <template #icon
          ><n-icon size="20"><DataBarVertical24Regular /></n-icon
        ></template>
        {{ t('Summary') }}
      </n-button>

      <router-link
        :to="{ name: 'certificationProject', params: { project } }"
        v-slot="{ href, navigate }"
        custom
      >
        <n-button tag="a" quaternary class="project-charts-link" :href="href" @click="navigate">
          <template #icon><ChartMultiple24Regular aria-hidden="true" /></template>
          {{ t('Project charts') }}
        </n-button>
      </router-link>

      <n-divider vertical />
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
          quaternary
          :loading="checking"
          :disabled="checking"
          @click="!allowTeamcenter && emit('check', 'docproof')"
        >
          <template #icon
            ><n-icon size="20"><Branch24Regular /></n-icon
          ></template>
          {{ t('Check Issues') }}
          <n-icon v-if="allowTeamcenter"><ChevronDown20Regular /></n-icon>
        </n-button>
      </n-dropdown>
      <n-button quaternary aria-haspopup="dialog" @click="emit('quality')">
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
        quaternary
        aria-label="Compliance document settings"
        @click="emit('settings')"
      >
        <template #icon><Settings24Regular /></template>{{ t('Settings') }}
      </n-button>
    </div>
    <div class="register-filters">
      <n-input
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
      <n-flex class="register-filter-actions" :size="10">
        <n-button @click="emit('filters')" aria-haspopup="dialog"
          ><template #icon><Options20Regular /></template>{{ t('Filters') }}</n-button
        >
        <n-button @click="emit('columns')" aria-haspopup="dialog"
          ><template #icon><ColumnTriple20Regular /></template>{{ t('Columns') }}</n-button
        >
      </n-flex>
    </div>
  </div>
</template>
<style scoped>
.register-project,
.register-title,
.register-commands,
.register-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.register-project {
  color: var(--register-muted);
  font-size: 15px;
}
.register-project .n-button {
  background: var(--register-surface);
  font-weight: 600;
  box-shadow: 0 2px 4px var(--register-border);
}
.register-title {
  justify-content: space-between;
  margin: 14px 0 20px;
}
h1 {
  font-size: clamp(24px, 2.45vw, 38px);
  line-height: 1.2;
  letter-spacing: -0.035em;
  margin: 0;
  font-weight: 750;
  color: var(--register-ink);
}
h1 span {
  font-size: 0.65em;
  color: var(--register-muted);
  margin-left: 6px;
  letter-spacing: 0;
}
.register-primary :deep(.n-button--default-type) {
  background: var(--register-surface);
}
.register-primary :deep(.n-button) {
  height: 40px;
  font-size: 15px;
  font-weight: 550;
}
.register-tools {
  background: var(--register-surface);
  border: 1px solid var(--register-border);
  border-bottom: 0;
  border-radius: 10px 10px 0 0;
}
.register-commands {
  padding: 8px 10px;
  gap: 6px;
  border-bottom: 1px solid var(--register-border);
}
.register-commands :deep(.n-button) {
  padding-inline: 10px;
  font-size: 15px;
  font-weight: 500;
}
.register-commands :deep(.n-button__content .n-icon) {
  margin-left: 5px;
}
.register-filter-actions,
.register-settings {
  margin-left: auto;
}
.register-filters {
  padding: 15px;
}
.register-search {
  width: min(320px, 100%);
}
.register-commands :deep(.n-divider) {
  margin: 0 5px;
}
@media (max-width: 760px) {
  .register-project {
    font-size: 13px;
    gap: 6px;
  }
  .register-title {
    margin: 10px 0 13px;
  }
  .register-commands :deep(.n-divider) {
    display: none;
  }
  .register-commands,
  .register-filters {
    padding: 8px;
  }
  .register-primary {
    width: 100%;
  }
  .register-primary :deep(.n-button--primary-type) {
    flex: auto;
  }
  .register-primary :deep(.n-button),
  .register-commands :deep(.n-button),
  .register-filters :deep(.n-button) {
    padding-inline: 7px;
    font-size: 13px;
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

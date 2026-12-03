<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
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
import { computed, h, ref, watch, type Component } from 'vue'
import ImportAuditHistory from '@/features/compliance/components/ImportAuditHistory.vue'

const props = defineProps<{
  searchValue: string
  quickFilterValue: string | null
  project: string
  canImport: boolean
  canCreate: boolean
  numberingDisabled?: boolean
  canDelete: boolean
  canViewAudits: boolean
  count: number
  pageSize: number
  checking: boolean
  progress: { completed: number; total: number }
}>()
const t = useInterfaceText()
const emit = defineEmits<{
  import: []
  importDoors: []
  create: []
  numberMissing: []
  summary: []
  check: []
  export: []
  settings: []
  pageSize: [value: number]
  search: [value: string]
  quickFilter: [value: string]
}>()
const importMenuOpen = ref(false)
const importHistory = ref<InstanceType<typeof ImportAuditHistory>>()
const importOptions = computed<DropdownOption[]>(() => {
  const options: DropdownOption[] = []
  if (props.canImport) {
    options.push(
      { key: 'excel', label: t('Import Excel'), icon: importIcon(ChannelAdd24Regular) },
      { key: 'doors', label: t('Import DOORS'), icon: importIcon(DatabaseLink20Regular) }
    )
  }
  if (props.canViewAudits) {
    if (options.length) options.push({ key: 'history-divider', type: 'divider' })
    options.push({ key: 'history', label: t('Import history'), icon: importIcon(History20Regular) })
  }
  return options
})
const search = ref(props.searchValue)
watch(
  () => props.searchValue,
  (value) => {
    search.value = value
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
      <slot name="allocations" />
      <ImportAuditHistory ref="importHistory" :allowed="canViewAudits" :project="project" />
      <n-button v-if="canCreate" @click="emit('create')">
        <template #icon
          ><n-icon size="24"><Add24Regular /></n-icon
        ></template>
        {{ t('New') }}
      </n-button>
      <n-button v-if="canCreate" :disabled="numberingDisabled" @click="emit('numberMissing')">
        {{ t('Assign missing numbers') }}
      </n-button>
      <n-button @click="emit('summary')">
        <template #icon
          ><n-icon size="24"><DataBarVertical24Regular /></n-icon
        ></template>
        {{ t('Summary') }}
      </n-button>
      <n-button :loading="checking" :disabled="checking" @click="emit('check')">
        <template #icon
          ><n-icon size="24"><Branch24Regular /></n-icon
        ></template>
        {{ t('Check Issues') }}
      </n-button>
      <n-text v-if="checking || progress.total" depth="3">
        Checked {{ progress.completed }}/{{ progress.total }}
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
      <n-button ghost color="#65B25D" @click="emit('export')">
        <template #icon
          ><n-icon size="24"><DocumentArrowDown20Regular /></n-icon
        ></template>
        {{ t('Export Excel') }}
      </n-button>
    </n-flex>
  </n-flex>
  <n-flex justify="end" class="toolbar-filters">
    <n-input
      v-model:value="search"
      clearable
      :placeholder="t('Search documents')"
      aria-label="Search compliance documents"
      style="width: min(280px, 100%)"
      @keyup.enter="emit('search', search.trim())"
      @clear="emit('search', '')"
    />
    <n-select
      clearable
      :placeholder="t('Quick filter')"
      aria-label="Compliance document quick filter"
      style="width: 180px"
      :options="[{ label: 'Archived', value: 'archived' }]"
      @update:value="emit('quickFilter', $event || '')"
    />
    <n-space>
      <strong>{{ t('Page Size') }}:</strong>
      <n-input-number
        :value="pageSize"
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

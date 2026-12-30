<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { showErrorMessage } from '@/shared/services/notify'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, h, onMounted, ref } from 'vue'
import { ArrowDown20Regular, ArrowUp20Regular } from '@vicons/fluent'
import { NFlex, NIcon, NButton, NTag, NText, useMessage, type DataTableColumns } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'
import {
  reorderProjects,
  exportProjects,
  fetchManagedProjects,
  type ManagedProject
} from '../api/projectManagement'
import { featureLabels, featureOptions } from '../models/management'
import type { ProjectCapability } from '../models/projectRegistry'
import { useProjectCatalogStore } from '../stores/projectCatalog'
import ProjectActionButton from './ProjectActionButton.vue'
import ProjectEditor from './ProjectEditor.vue'
import ProjectImport from './ProjectImport.vue'

const t = useInterfaceText()

const message = useMessage()
const catalog = useProjectCatalogStore()
const projects = ref<ManagedProject[]>([])
const loading = ref(false)
const exporting = ref(false)
const error = ref<ErrorFeedback>('')
const query = ref('')
const status = ref<'active' | 'inactive' | null>(null)
const featureFilter = ref<ProjectCapability | null>(null)
const dialog = ref<'edit' | 'import' | null>(null)
const current = ref<ManagedProject>()
const filtered = computed(() => {
  const term = query.value.trim().toLocaleLowerCase('tr')
  return projects.value.filter(
    (p) =>
      (!status.value || p.enabled === (status.value === 'active')) &&
      (!featureFilter.value || p.capabilities.includes(featureFilter.value)) &&
      [p.name, p.slug, p.group?.label].some((part) => part?.toLocaleLowerCase('tr').includes(term))
  )
})
function edit(project?: ManagedProject) {
  current.value = project
  dialog.value = 'edit'
}
const canMove = computed(
  () =>
    !loading.value && !error.value && !query.value.trim() && !status.value && !featureFilter.value
)
async function move(project: ManagedProject, offset: number) {
  const index = projects.value.indexOf(project)
  const to = index + offset
  if (!canMove.value || index < 0 || to < 0 || to >= projects.value.length) return
  const next = [...projects.value]
  next.splice(index, 1)
  next.splice(to, 0, project)
  loading.value = true
  try {
    await reorderProjects(next)
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e), message)
  } finally {
    loading.value = false
    await load(true)
  }
}

function moveButton(project: ManagedProject, direction: -1 | 1) {
  const up = direction === -1
  return h(
    NButton,
    {
      size: 'small',
      quaternary: true,
      circle: true,
      'aria-label': (up ? t('Move up') : t('Move down')) + ' ' + project.name,
      disabled: !canMove.value || projects.value[up ? 0 : projects.value.length - 1] === project,
      onClick: () => move(project, direction)
    },
    { icon: () => h(NIcon, null, () => h(up ? ArrowUp20Regular : ArrowDown20Regular)) }
  )
}
const columns = computed<DataTableColumns<ManagedProject>>(() => [
  {
    title: t('Order'),
    key: 'order',
    width: 90,
    render: (p) => h(NFlex, { size: 4, wrap: false }, () => [moveButton(p, -1), moveButton(p, 1)])
  },
  {
    title: t('Project'),
    key: 'name',
    minWidth: 175,
    render: (p) =>
      h('div', { style: 'overflow-wrap:anywhere' }, [
        h('strong', p.name),
        h('br'),
        h(NText, { depth: 3 }, () => p.slug)
      ])
  },
  {
    title: t('Group'),
    key: 'group',
    width: '16%',
    render: (p) => h('div', { style: 'overflow-wrap:anywhere' }, p.group?.label || '—')
  },
  {
    title: t('Project features'),
    key: 'capabilities',
    width: '30%',
    render: (p) =>
      p.capabilities.length
        ? h(NFlex, { size: [6, 4], wrap: true }, () =>
            p.capabilities.map((key) =>
              h(NTag, { key, size: 'small', bordered: false }, () => t(featureLabels[key]))
            )
          )
        : '—'
  },
  {
    title: t('Status'),
    key: 'enabled',
    width: 96,
    render: (p) =>
      h(NTag, { size: 'small', type: p.enabled ? 'success' : 'default' }, () =>
        p.enabled ? t('Active') : t('Inactive')
      )
  },
  {
    title: '',
    key: 'edit',
    fixed: 'right',
    width: 114,
    render: (p) =>
      h(
        NButton,
        {
          size: 'small',
          disabled: loading.value,
          'aria-label': t('Edit') + ' ' + p.name,
          onClick: () => edit(p)
        },
        () => t('Edit')
      )
  }
])

async function load(refresh = false) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const [items] = await Promise.all([
      fetchManagedProjects(),
      refresh ? catalog.refreshCatalog() : undefined
    ])
    projects.value = items
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
  } finally {
    loading.value = false
  }
}

function saved(result: string) {
  dialog.value = null
  message.success(result)
  void load(true)
}

async function download() {
  exporting.value = true
  try {
    saveBlobAsFile(await exportProjects(), 'aw-center-projects.v2.json')
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e), message)
  } finally {
    exporting.value = false
  }
}
onMounted(() => load())
</script>

<template>
  <n-card :title="t('Projects')">
    <template #header-extra>
      <ProjectActionButton action="refresh" :loading="loading" @click="load(true)" />
    </template>
    <n-space vertical size="large">
      <n-flex>
        <n-button type="primary" :disabled="loading || !!error" @click="edit()">{{
          t('New project')
        }}</n-button>
        <n-flex :size="4" :wrap="false">
          <ProjectActionButton
            action="import"
            :disabled="loading || !!error"
            @click="dialog = 'import'"
          />
          <ProjectActionButton
            action="export"
            :disabled="!projects.length || loading || !!error"
            :loading="exporting"
            @click="download"
          />
        </n-flex>
      </n-flex>
      <RecoveryAlert
        v-if="error"
        :message="error"
        :busy="loading"
        :action-label="errorText('Reload projects', 'Projeleri yenile')"
        @action="load(true)"
      />
      <n-spin v-else-if="loading && !projects.length" :aria-label="t('Loading projects')" />
      <n-empty
        v-else-if="!projects.length"
        :description="t('No projects yet. Create your first project or import a project file.')"
      />
      <template v-else>
        <n-flex align="center">
          <n-input
            v-model:value="query"
            clearable
            :placeholder="t('Search by name, code or group')"
            :aria-label="t('Search projects')"
            style="flex: 2 1 14rem"
          />
          <n-select
            v-model:value="status"
            clearable
            :aria-label="t('Status')"
            :placeholder="t('All statuses')"
            style="flex: 1 1 10rem"
            :options="[
              { value: 'active', label: t('Active') },
              { value: 'inactive', label: t('Inactive') }
            ]"
          />
          <n-select
            v-model:value="featureFilter"
            clearable
            :aria-label="t('Project feature')"
            :placeholder="t('All features')"
            :options="featureOptions(t)"
            style="flex: 1 1 12rem"
          />
          <n-text depth="3" role="status"
            >{{ filtered.length }} / {{ projects.length }} {{ t('projects') }}</n-text
          >
        </n-flex>
        <n-text v-if="!canMove && !loading" depth="3">{{
          t('Clear the filters to reorder projects.')
        }}</n-text>
        <n-data-table
          table-layout="fixed"
          :columns="columns"
          :data="filtered"
          :loading="loading"
          :row-key="(p: ManagedProject) => p.slug"
          :scroll-x="880"
          :pagination="{ pageSize: 25 }"
        />
      </template>
    </n-space>
  </n-card>
  <ProjectEditor
    v-if="dialog === 'edit'"
    :project="current"
    :projects="projects"
    @close="dialog = null"
    @saved="saved"
  />
  <ProjectImport v-if="dialog === 'import'" @close="dialog = null" @saved="saved" />
</template>

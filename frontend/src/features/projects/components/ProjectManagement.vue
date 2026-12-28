<script setup lang="ts">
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
import { moduleLabels, moduleOptions } from '../models/management'
import type { ProjectCapability } from '../models/projectRegistry'
import { useProjectCatalogStore } from '../stores/projectCatalog'
import ProjectActionButton from './ProjectActionButton.vue'
import ProjectEditor from './ProjectEditor.vue'
import ProjectImport from './ProjectImport.vue'
import ProjectSettingsEditor from './ProjectSettingsEditor.vue'

const message = useMessage()
const catalog = useProjectCatalogStore()
const projects = ref<ManagedProject[]>([])
const loading = ref(false)
const exporting = ref(false)
const error = ref<ErrorFeedback>('')
const query = ref('')
const status = ref<'active' | 'inactive' | null>(null)
const moduleFilter = ref<ProjectCapability | null>(null)
const dialog = ref<'edit' | 'settings' | 'import' | null>(null)
const current = ref<ManagedProject>()
const filtered = computed(() => {
  const term = query.value.trim().toLocaleLowerCase('tr')
  return projects.value.filter(
    (p) =>
      (!status.value || p.enabled === (status.value === 'active')) &&
      (!moduleFilter.value || p.capabilities.includes(moduleFilter.value)) &&
      [p.name, p.slug, p.group?.label].some((part) => part?.toLocaleLowerCase('tr').includes(term))
  )
})
function edit(project?: ManagedProject) {
  current.value = project
  dialog.value = 'edit'
}
const canMove = computed(
  () =>
    !loading.value && !error.value && !query.value.trim() && !status.value && !moduleFilter.value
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
      'aria-label': (up ? 'Yukarı taşı ' : 'Aşağı taşı ') + project.name,
      disabled: !canMove.value || projects.value[up ? 0 : projects.value.length - 1] === project,
      onClick: () => move(project, direction)
    },
    { icon: () => h(NIcon, null, () => h(up ? ArrowUp20Regular : ArrowDown20Regular)) }
  )
}
const columns: DataTableColumns<ManagedProject> = [
  {
    title: 'Sıra',
    key: 'order',
    width: 90,
    render: (p) => h(NFlex, { size: 4, wrap: false }, () => [moveButton(p, -1), moveButton(p, 1)])
  },
  {
    title: 'Proje',
    key: 'name',
    minWidth: 175,
    render: (p) =>
      h('div', { style: 'overflow-wrap:anywhere' }, [
        h('strong', p.name),
        h('br'),
        h(NText, { depth: 3 }, () => p.slug)
      ])
  },
  { title: 'Grup', key: 'group', minWidth: 118, render: (p) => p.group?.label || '—' },
  {
    title: 'Modüller',
    key: 'capabilities',
    minWidth: 148,
    render: (p) => p.capabilities.map((key) => moduleLabels[key]).join(' · ') || '—'
  },
  {
    title: 'Durum',
    key: 'enabled',
    width: 96,
    render: (p) =>
      h(NTag, { size: 'small', type: p.enabled ? 'success' : 'default' }, () =>
        p.enabled ? 'Etkin' : 'Pasif'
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
          'aria-label': 'Düzenle ' + p.name,
          onClick: () => edit(p)
        },
        () => 'Düzenle'
      )
  }
]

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
    saveBlobAsFile(await exportProjects(), 'aw-center-projects.v1.json')
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e), message)
  } finally {
    exporting.value = false
  }
}
onMounted(() => load())
</script>

<template>
  <n-card title="Projeler">
    <template #header-extra>
      <ProjectActionButton action="refresh" :loading="loading" @click="load(true)" />
    </template>
    <n-space vertical size="large">
      <n-flex>
        <n-button type="primary" :disabled="loading || !!error" @click="edit()"
          >Yeni proje</n-button
        >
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
        <n-button @click="dialog = 'settings'">Ortak ayarlar</n-button>
      </n-flex>
      <RecoveryAlert
        v-if="error"
        :message="error"
        :busy="loading"
        :action-label="errorText('Reload projects', 'Projeleri yenile')"
        @action="load(true)"
      />
      <n-spin v-else-if="loading && !projects.length" aria-label="Projeler yükleniyor" />
      <n-empty
        v-else-if="!projects.length"
        description="Henüz proje yok. İlk projenizi oluşturun veya proje dosyanızı içe aktarın."
      />
      <template v-else>
        <n-flex align="center">
          <n-input
            v-model:value="query"
            clearable
            placeholder="Ad, kod veya grup ara"
            aria-label="Proje ara"
            style="flex: 2 1 14rem"
          />
          <n-select
            v-model:value="status"
            clearable
            aria-label="Durum"
            placeholder="Tüm durumlar"
            style="flex: 1 1 10rem"
            :options="[
              { value: 'active', label: 'Etkin' },
              { value: 'inactive', label: 'Pasif' }
            ]"
          />
          <n-select
            v-model:value="moduleFilter"
            clearable
            aria-label="Modül"
            placeholder="Tüm modüller"
            :options="moduleOptions"
            style="flex: 1 1 12rem"
          />
          <n-text depth="3" role="status"
            >{{ filtered.length }} / {{ projects.length }} proje</n-text
          >
        </n-flex>
        <n-text v-if="!canMove && !loading" depth="3">Sıralamak için filtreleri temizleyin.</n-text>
        <n-data-table
          :columns="columns"
          :data="filtered"
          :loading="loading"
          :row-key="(p: ManagedProject) => p.slug"
          :scroll-x="770"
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
  <ProjectSettingsEditor v-if="dialog === 'settings'" @close="dialog = null" @saved="saved" />
</template>

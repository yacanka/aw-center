<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import type { ErrorFeedback } from '@/shared/api/apiError'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import CompDocStatusSettings from '@/features/compliance/components/CompDocStatusSettings.vue'

import { viewPreferences } from '@/shared/utils/viewPreferences'
import { useSessionStore } from '@/features/session/stores/session'
const session = useSessionStore()
const route = useRoute()
const router = useRouter()
const catalog = useProjectCatalogStore()
const project = computed(() => {
  if (typeof route.query.project === 'string') return route.query.project
  return catalog.complianceProjects.length === 1 ? catalog.complianceProjects[0].slug : ''
})
const sizePreferences = computed(() =>
  viewPreferences(session.getUser.id, 'compdocs-size', project.value)
)
const options = computed(() =>
  catalog.complianceProjects.map((item) => ({ label: item.name, value: item.slug }))
)
const canView = computed(
  () =>
    catalog.status === 'ready' && catalog.hasManagementRole(project.value, 'compliance', 'viewer')
)
const pageSize = ref(8)
const error = ref<ErrorFeedback>('')
const savedPageSize = ref<number | null>(null)
const dirty = computed(() => savedPageSize.value !== null && pageSize.value !== savedPageSize.value)

function load() {
  savedPageSize.value = null
  error.value = ''
  if (!canView.value) return
  try {
    pageSize.value = Math.min(200, Math.max(1, Number(sizePreferences.value.read().size) || 8))
    savedPageSize.value = pageSize.value
  } catch {
    error.value = errorText(
      'Browser storage is unavailable. Enable it and retry to manage your preferences.',
      'Tercihlerinizi değiştirmek için tarayıcıda depolamaya izin verip tekrar deneyin.'
    )
  }
}
function save() {
  if (!canView.value || !dirty.value || error.value) return
  try {
    sizePreferences.value.save({ size: pageSize.value })
    savedPageSize.value = pageSize.value
    window.$message.success('Settings saved.')
  } catch {
    window.$message.error(
      errorText(
        'Settings could not be saved. Check browser storage and try again.',
        'Ayarlar kaydedilemedi. Tarayıcı depolama izinlerini kontrol edip tekrar deneyin.'
      )
    )
  }
}
function discard() {
  if (savedPageSize.value !== null) pageSize.value = savedPageSize.value
}
function confirmLeave() {
  return !dirty.value || window.confirm('Discard unsaved compliance document settings?')
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}
window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
onBeforeRouteLeave(confirmLeave)
onBeforeRouteUpdate((to) => to.query.project === route.query.project || confirmLeave())
watch([project, canView], load, { immediate: true })
void catalog.load().catch(() => undefined)
</script>

<template>
  <main class="compdoc-settings">
    <header>
      <n-button
        text
        @click="
          router.push(
            canView
              ? { name: 'compdocs', params: { project } }
              : { name: 'compdocsHome', query: { view: 'documents' } }
          )
        "
        >Back to compliance documents</n-button
      >
      <h1>Compliance document settings</h1>
      <n-text depth="3">Manage shared project statuses and your rows-per-page preference.</n-text>
    </header>
    <n-card title="Project" size="small">
      <n-select
        :value="project || null"
        :options="options"
        :loading="catalog.status === 'loading'"
        placeholder="Select a project"
        aria-label="Project"
        @update:value="router.push({ name: 'compdocsSettings', query: { project: $event } })"
      />
    </n-card>
    <CompDocStatusSettings
      v-if="project && canView"
      :key="project"
      :project="project"
      :can-manage="catalog.hasManagementRole(project, 'compliance', 'manager')"
    />
    <n-alert v-if="catalog.error" type="error"
      ><ErrorMessage :message="catalog.error" />
      <n-button @click="catalog.load(true).catch(() => undefined)">Retry</n-button></n-alert
    >
    <n-alert v-else-if="project && catalog.status === 'ready' && !canView" type="warning"
      >You do not have permission to view this project's compliance documents.</n-alert
    >
    <n-empty v-else-if="!project" description="Select a project to view its settings." />
    <n-alert v-else-if="error" type="error"
      ><ErrorMessage :message="error" /> <n-button @click="load">Retry</n-button></n-alert
    >
    <template v-else-if="canView">
      <n-card title="Table display" size="small">
        <n-form-item label="Rows per page">
          <n-input-number
            :value="pageSize"
            :min="1"
            :max="200"
            :precision="0"
            :show-button="true"
            :update-value-on-input="false"
            :on-update:value="(value: number | null) => (pageSize = value || 8)"
            aria-label="Rows per page"
          />
        </n-form-item>
        <n-text depth="3">Saved in this browser for the selected project.</n-text>
      </n-card>
      <n-card size="small" class="save-bar">
        <n-flex justify="space-between" align="center">
          <n-text depth="3" role="status">{{
            dirty ? 'You have unsaved changes.' : 'All changes saved.'
          }}</n-text>
          <n-space
            ><n-button :disabled="!dirty" @click="discard">Discard changes</n-button
            ><n-button type="primary" :disabled="!dirty" @click="save"
              >Save settings</n-button
            ></n-space
          >
        </n-flex>
      </n-card>
    </template>
  </main>
</template>

<style scoped>
.compdoc-settings {
  max-width: 1080px;
  margin: 0 auto;
  display: grid;
  gap: 20px;
  min-width: 0;
  padding-bottom: 20px;
}
h1 {
  font-size: 26px;
  line-height: 1.3;
  margin: 16px 0 8px;
}
.save-bar {
  position: sticky;
  bottom: 12px;
  z-index: 2;
}
@media (max-width: 600px) {
  h1 {
    font-size: 22px;
  }
  .save-bar {
    position: static;
  }
}
</style>

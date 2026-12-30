<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import PanelReferences from '../components/PanelReferences.vue'
import { provideOrganizationDirectory } from '../composables/organizationController'
import { assignmentRemovalNotice, type IPanel } from '../models/orgs'
import { useRefreshAccess } from '../composables/useOrganizationData'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'
import PanelsPopup from '../components/PanelsPopup.vue'
import PanelUpload from '../components/PanelUpload.vue'

const props = defineProps<{ project: string }>()
const store = provideOrganizationDirectory(props.project)
const refreshAccess = useRefreshAccess()
const canManage = computed(() => store.canManageProject(props.project))
const canImport = computed(
  () =>
    canManage.value &&
    store.getProjects.some((p) => p.slug === props.project && p.can_import_panels)
)
const editor = ref<InstanceType<typeof PanelsPopup>>()
const upload = ref<InstanceType<typeof PanelUpload>>()
const search = ref('')
const page = ref(1)
const pageSize = 12
const error = ref<ErrorFeedback>('')
const linkedPanel = ref<number>()
const deleting = ref(false)
function chapters(panel: IPanel) {
  return panel.ata_chapters?.map((item) => item.ata).join(', ') || panel.ata
}
const matches = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return store.getPanels.filter((panel) =>
    [panel.name, chapters(panel)].some((field) => field?.toLocaleLowerCase().includes(query))
  )
})
watch(search, () => {
  page.value = 1
})
watch(
  () => matches.value.length,
  (count) => {
    page.value = Math.min(page.value, Math.max(1, Math.ceil(count / pageSize)))
  }
)
async function load() {
  error.value = ''
  try {
    await store.fetchPanels()
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
  }
}
function remove(panel: IPanel) {
  if (panel.id === undefined || deleting.value) return
  const id = panel.id
  window.$dialog.warning({
    title: errorText('Delete panel?', 'Panel silinsin mi?'),
    content: errorText(
      `Delete ${panel.name} and its responsible assignments? ${assignmentRemovalNotice}`,
      `${panel.name} paneli ve sorumlu atamaları silinsin mi? Projedeki son atama kaldırıldığında otomatik okuma izni ve tüm kişisel sertifikasyon izinleri kaldırılır. Grup izinleri korunur.`
    ),
    positiveText: errorText('Delete panel', 'Paneli sil'),
    negativeText: errorText('Cancel', 'Vazgeç'),
    async onPositiveClick() {
      if (deleting.value) return false
      deleting.value = true
      linkedPanel.value = undefined
      try {
        await store.deletePanel(id)
      } catch (error) {
        if (getApiErrorCode(error) === 'PANEL_IN_USE') linkedPanel.value = id
        return
      } finally {
        deleting.value = false
      }
      await refreshAccess()
    }
  })
}
onMounted(load)
</script>
<template>
  <OrganizationDirectory
    :title="errorText('Panels', 'Paneller')"
    :description="
      errorText(
        'Manage panels and their ATA chapters for this project.',
        'Bu projenin panellerini ve ATA bölümlerini yönetin.'
      )
    "
    :loading="store.isLoading"
    :error="error"
    :count="matches.length"
    :empty="
      search
        ? errorText('No panels match your search.', 'Aramanızla eşleşen panel yok.')
        : errorText('No panels in this project.', 'Bu projede panel yok.')
    "
    @retry="load"
  >
    <template v-if="canManage" #actions
      ><n-button v-if="canImport" @click="upload?.openModal()">{{
        errorText('Import Excel', 'Excel’den içe aktar')
      }}</n-button
      ><n-button type="primary" @click="editor?.openModal({ project, name: '', ata: '' }, 'new')">{{
        errorText('New panel', 'Yeni panel')
      }}</n-button></template
    >
    <template #filters>
      <PanelReferences v-if="linkedPanel" :panel-id="linkedPanel" :project="project" />
      <n-input
        v-model:value="search"
        clearable
        :placeholder="errorText('Find a panel or ATA chapter', 'Panel veya ATA bölümü ara')"
        :input-props="{ 'aria-label': errorText('Find panels', 'Panel ara') }"
    /></template>
    <n-list-item
      v-for="panel in matches.slice((page - 1) * pageSize, page * pageSize)"
      :key="panel.id"
    >
      <div class="record">
        <strong>{{ panel.name }}</strong>
        <span>{{
          chapters(panel)
            ? 'ATA ' + chapters(panel)
            : errorText('No ATA chapters', 'ATA bölümü yok')
        }}</span>
        <n-flex v-if="canManage" size="small"
          ><n-button size="small" @click="editor?.openModal(panel, 'update')">{{
            errorText('Edit', 'Düzenle')
          }}</n-button
          ><n-button size="small" quaternary type="error" @click="remove(panel)">{{
            errorText('Delete', 'Sil')
          }}</n-button></n-flex
        >
      </div>
    </n-list-item>
    <template #pagination
      ><n-pagination
        v-if="matches.length > pageSize"
        v-model:page="page"
        :item-count="matches.length"
        :page-size="pageSize"
        :page-slot="3"
    /></template>
  </OrganizationDirectory>
  <PanelsPopup ref="editor" /><PanelUpload v-if="canImport" ref="upload" />
</template>

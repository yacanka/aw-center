<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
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
    title: 'Delete panel?',
    content: `Delete ${panel.name} and its responsible assignments? ${assignmentRemovalNotice}`,
    positiveText: 'Delete panel',
    negativeText: 'Cancel',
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
    title="Panels"
    description="Manage panels and their ATA chapters for this project."
    :loading="store.isLoading"
    :error="error"
    :count="matches.length"
    :empty="search ? 'No panels match your search.' : 'No panels in this project.'"
    @retry="load"
  >
    <template v-if="canManage" #actions
      ><n-button @click="upload?.openModal()">Import Excel</n-button
      ><n-button type="primary" @click="editor?.openModal({ project, name: '', ata: '' }, 'new')"
        >New panel</n-button
      ></template
    >
    <template #filters>
      <PanelReferences v-if="linkedPanel" :panel-id="linkedPanel" :project="project" />
      <n-input
        v-model:value="search"
        clearable
        placeholder="Find a panel or ATA chapter"
        :input-props="{ 'aria-label': 'Find panels' }"
    /></template>
    <n-list-item
      v-for="panel in matches.slice((page - 1) * pageSize, page * pageSize)"
      :key="panel.id"
    >
      <div class="record">
        <strong>{{ panel.name }}</strong>
        <span>{{ chapters(panel) ? 'ATA ' + chapters(panel) : 'No ATA chapters' }}</span>
        <n-flex v-if="canManage" size="small"
          ><n-button size="small" @click="editor?.openModal(panel, 'update')">Edit</n-button
          ><n-button size="small" quaternary type="error" @click="remove(panel)"
            >Delete</n-button
          ></n-flex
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
  <PanelsPopup ref="editor" /><PanelUpload ref="upload" />
</template>

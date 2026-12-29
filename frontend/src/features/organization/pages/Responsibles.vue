<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useSessionStore } from '@/features/session/stores/session'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { provideOrganizationDirectory } from '../composables/organizationController'
import { assignmentRemovalNotice, type IPerson, type IResponsible } from '../models/orgs'
import { useRefreshAccess } from '../composables/useOrganizationData'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'
import ResponsiblePopup from '../components/ResponsiblePopup.vue'

const props = defineProps<{
  project: string
  initialPanel: number | null
  newAssignmentFor?: IPerson | null
}>()
const emit = defineEmits<{ 'assignment-opened': [] }>()
const store = provideOrganizationDirectory(props.project)
const refreshAccess = useRefreshAccess()
const canManage = computed(() => store.canManageProject(props.project))
const editor = ref<InstanceType<typeof ResponsiblePopup>>()
const panel = ref(props.initialPanel)
const preferences = viewPreferences(
  useSessionStore().getUser.id,
  'responsible-filters',
  props.project
)
let explicitPanel = props.initialPanel !== null
const options = computed(() =>
  store.getPanels.flatMap((p) => (p.id === undefined ? [] : [{ label: p.name, value: p.id }]))
)
const page = ref(1)
const error = ref<ErrorFeedback>('')
const loading = ref(false)
let revision = 0
async function load() {
  const request = ++revision
  loading.value = true
  error.value = ''
  try {
    await store.fetchResponsibles(String(panel.value ?? ''), page.value)
  } catch (e) {
    if (request === revision) error.value = formatApiErrorFeedback(e)
  } finally {
    if (request === revision) loading.value = false
  }
}
async function initialize() {
  error.value = ''
  loading.value = true
  try {
    await store.fetchPanels()
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
    loading.value = false
    return
  }
  if (props.newAssignmentFor && canManage.value) {
    add(props.newAssignmentFor)
    emit('assignment-opened')
  }
  if (!explicitPanel && panel.value === null) {
    const saved = preferences.read().panel
    const available = options.value.find((option) => option.value === saved)
    // Restored filters are for browsing only. Do not reuse them for a new assignment.
    if (available) {
      panel.value = available.value
      return
    }
  }
  await load()
}
function selectPanel(id: number | null) {
  explicitPanel = true
  preferences.save({ panel: id })
  panel.value = id
  page.value = 1
}
watch([panel, page], load)
function add(person?: IPerson) {
  editor.value?.openModal(
    {
      project: props.project,
      panel: !person && explicitPanel ? panel.value : null,
      person_id: person?.person_id ?? '',
      name: person?.name ?? '',
      email: person?.email ?? '',
      responsibility_role: ''
    },
    'new'
  )
}
function remove(item: IResponsible) {
  const { id, version } = item
  if (id === undefined || version === undefined) return
  window.$dialog.warning({
    title: 'Remove assignment?',
    content: `Remove ${item.name} as ${item.responsibility_role} from ${item.panel_name || 'this project'}? ${assignmentRemovalNotice}`,
    positiveText: 'Remove assignment',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await store.deleteResponsible(id, version)
        refreshAccess()
        if (!store.getResponsibles.length && page.value > 1) page.value--
        else await load()
      } catch {
        return false
      }
    }
  })
}
onMounted(initialize)
</script>
<template>
  <OrganizationDirectory
    title="Responsibles"
    description="See responsibilities across the project, panels and ATA chapters."
    :count="store.getResponsibles.length"
    :error="error"
    :loading="loading"
    :empty="panel ? 'No assignments for this panel.' : 'No assignments in this project.'"
    @retry="initialize"
  >
    <template v-if="canManage" #actions
      ><n-button type="primary" :disabled="loading || !!error" @click="add()"
        >New assignment</n-button
      ></template
    >
    <template #filters
      ><n-select
        :value="panel"
        filterable
        clearable
        placeholder="All panels"
        :options="options"
        :input-props="{ 'aria-label': 'Filter by panel' }"
        @update:value="selectPanel"
    /></template>
    <n-list-item v-for="item in store.getResponsibles" :key="item.id">
      <div class="record">
        <div>
          <strong>{{ item.name }}</strong
          ><small>{{ item.person_id }} · {{ item.email }}</small>
        </div>
        <div>
          <n-tag size="small" :bordered="false">{{ item.responsibility_role }}</n-tag>
          {{ item.panel_name || 'Project-wide'
          }}<small v-if="item.panel">{{
            item.panel_ata ? 'ATA ' + item.panel_ata : 'Panel-wide'
          }}</small>
        </div>
        <n-flex v-if="canManage" size="small"
          ><n-button size="small" @click="editor?.openModal({ ...item, project }, 'update')"
            >Edit</n-button
          ><n-button size="small" quaternary type="error" @click="remove(item)"
            >Remove</n-button
          ></n-flex
        >
      </div>
    </n-list-item>
    <template #pagination
      ><n-pagination
        v-if="store.responsiblesCount > 12"
        v-model:page="page"
        :item-count="store.responsiblesCount"
        :page-size="12"
        :page-slot="3"
    /></template>
  </OrganizationDirectory>
  <ResponsiblePopup ref="editor" @saved="load" />
</template>

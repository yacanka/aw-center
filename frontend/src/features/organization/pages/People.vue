<template>
  <OrganizationDirectory
    title="People"
    description="Shared directory across projects. Open a person’s assignments to see their project responsibilities."
    :count="store.getPeople.length"
    :loading="store.isLoading"
    :error="error"
    :empty="search ? 'No people match your search.' : 'No people in the directory.'"
    @retry="load"
  >
    <template v-if="canManageDirectory" #actions>
      <n-button @click="peopleUpload?.openModal()">Import people</n-button>
      <n-button
        type="primary"
        @click="peoplePopup?.openModal({ person_id: '', name: '', email: '' }, 'new')"
        >New person</n-button
      >
    </template>
    <template #filters
      ><n-input
        v-model:value="search"
        clearable
        :maxlength="100"
        placeholder="Find by name, ID or email"
        :input-props="{ 'aria-label': 'Find people' }"
    /></template>
    <n-list-item v-for="person in store.getPeople" :key="person.id">
      <div class="record">
        <div>
          <strong>{{ person.name }}</strong
          ><small>{{ person.person_id }}</small>
        </div>
        <span
          >{{ person.email
          }}<small v-if="canManageAccess">{{
            person.username ? '@' + person.username : 'No linked account'
          }}</small></span
        >
        <n-flex size="small"
          ><n-button secondary size="small" @click="showPersonAssignments(person)"
            >View assignments</n-button
          >
          <n-button v-if="canManageAccess" size="small" @click="accountPerson = person"
            >Account</n-button
          >
          <template v-if="canManageDirectory"
            ><n-button size="small" @click="peoplePopup?.openModal(person, 'update')">Edit</n-button
            ><n-button size="small" quaternary type="error" @click="deletePerson(person)"
              >Delete</n-button
            ></template
          ></n-flex
        >
      </div>
    </n-list-item>
    <template #pagination
      ><n-pagination
        v-model:page="page"
        :page-size="pageSize"
        :item-count="store.peoplePagination.count"
        :page-slot="3"
        show-size-picker
        :page-sizes="[24, 50, 100]"
        @update:page-size="changeSize"
    /></template>
  </OrganizationDirectory>
  <n-modal
    v-model:show="showAssignments"
    preset="card"
    :title="`Project responsibilities · ${selectedPerson?.name || ''}`"
    class="app-modal app-modal--large"
  >
    <n-spin :show="assignmentLoading">
      <n-alert v-if="assignmentError" type="error"
        ><ErrorMessage :message="assignmentError"
      /></n-alert>
      <n-list v-else-if="assignments.length">
        <n-list-item v-for="item in assignments" :key="item.id">
          <n-flex align="center">
            <n-button text type="primary" @click="openProjectAssignment(item)"
              >{{ item.project_name }} · {{ item.panel_name || 'Project-wide' }}</n-button
            >
            <n-text
              >{{ item.role
              }}{{
                item.panel ? ' · ' + (item.panel_ata ? 'ATA ' + item.panel_ata : 'Panel-wide') : ''
              }}</n-text
            >
            <n-button
              v-if="store.canManageProject(item.project)"
              size="small"
              @click="confirmRemove(item)"
              >Remove assignment</n-button
            >
          </n-flex>
        </n-list-item>
      </n-list>
      <n-empty
        v-else-if="!assignmentLoading"
        description="No assignments in your accessible projects."
      />
      <n-pagination
        v-if="assignmentCount > 20"
        v-model:page="assignmentPage"
        :page-size="20"
        :item-count="assignmentCount"
        @update:page="loadAssignments"
      />
    </n-spin>
    <template #footer v-if="store.canManageProject(project) && selectedPerson">
      <n-button type="primary" :loading="loadingPanels" @click="assignPerson"
        >New assignment</n-button
      >
    </template>
  </n-modal>
  <ResponsiblePopup ref="assignmentEditor" @saved="loadAssignments" />
  <AccountPopup
    v-if="canManageAccess && accountPerson"
    :project="project"
    :person="accountPerson"
    @close="accountPerson = null"
    @saved="load"
  />
  <PeoplePopup ref="peoplePopup" @saved="load" />
  <PeopleUpload ref="peopleUpload" :query="query" />
</template>
<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'
import { computed, ref, watch, onMounted } from 'vue'
import {
  fetchPersonAssignments,
  removePersonAssignment,
  type PersonAssignment
} from '../api/organizationPeople'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { provideOrganizationDirectory } from '../composables/organizationController'
import { useSessionStore } from '@/features/session/stores/session'
import { assignmentRemovalNotice, type IPerson } from '../models/orgs'
import { useRefreshAccess } from '../composables/useOrganizationData'
import AccountPopup from '../components/AccountPopup.vue'
import PeoplePopup from '../components/PeoplePopup.vue'
import ResponsiblePopup from '../components/ResponsiblePopup.vue'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import PeopleUpload from '../components/PeopleUpload.vue'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'

const props = defineProps<{ project: string }>()
const emit = defineEmits<{ 'open-assignment': [item: PersonAssignment] }>()
const store = provideOrganizationDirectory(props.project)
const session = useSessionStore()
const refreshAccess = useRefreshAccess()
const projectAccess = computed(() => store.getProjects.find((p) => p.slug === props.project))
const canManageDirectory = computed(() => projectAccess.value?.can_manage_people)
const canManageAccess = computed(() => projectAccess.value?.can_manage_access)
const accountPerson = ref<IPerson | null>(null)
const peoplePopup = ref<InstanceType<typeof PeoplePopup>>()
const peopleUpload = ref<InstanceType<typeof PeopleUpload>>()
const search = ref('')
const appliedSearch = ref('')
const page = ref(1)
const prefs = viewPreferences(session.getUser.id, 'people')
const previousSize = prefs.read().pageSize
const pageSize = ref(
  typeof previousSize === 'number' && [24, 50, 100].includes(previousSize) ? previousSize : 24
)
const query = computed(() => ({
  page: page.value,
  page_size: pageSize.value,
  search: appliedSearch.value
}))
const error = ref<ErrorFeedback>('')
async function load() {
  const requested = query.value
  error.value = ''
  try {
    await store.fetchPeople(true, requested)
  } catch (e) {
    if (requested === query.value) error.value = formatApiErrorFeedback(e)
  }
}
useDebouncedSearch([search], () => {
  appliedSearch.value = search.value.trim()
  page.value = 1
})
watch(query, load)
function changeSize(size: number) {
  prefs.save({ pageSize: size })
  pageSize.value = size
  page.value = 1
}
onMounted(load)
function deletePerson(person: IPerson) {
  const { id, version } = person
  if (id === undefined || version === undefined) return
  window.$dialog.warning({
    title: 'Delete from shared directory?',
    content: `Delete ${person.name} from the shared people directory? Remove their project assignments first.`,
    positiveText: 'Delete person',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await store.deletePerson(id, version)
        if (!store.getPeople.length && page.value > 1) page.value--
        else await load()
      } catch {
        return false
      }
    }
  })
}
const selectedPerson = ref<IPerson | null>(null)
const assignments = ref<PersonAssignment[]>([])
const showAssignments = ref(false)
const assignmentError = ref<ErrorFeedback>('')
const assignmentPage = ref(1)
const assignmentCount = ref(0)
const assignmentLoading = ref(false)
let assignmentRevision = 0
const assignmentEditor = ref<InstanceType<typeof ResponsiblePopup>>()
const loadingPanels = ref(false)
async function assignPerson() {
  const person = selectedPerson.value
  if (!person || loadingPanels.value || !store.canManageProject(props.project)) return
  loadingPanels.value = true
  try {
    await store.fetchPanels()
    if (!showAssignments.value || person !== selectedPerson.value) return
    assignmentEditor.value?.openModal(
      {
        project: props.project,
        person_id: person.person_id,
        name: person.name,
        email: person.email,
        panel: null,
        responsibility_role: ''
      },
      'new'
    )
  } catch (e) {
    assignmentError.value = formatApiErrorFeedback(e)
  } finally {
    loadingPanels.value = false
  }
}

async function loadAssignments() {
  if (!selectedPerson.value?.id) return
  const request = ++assignmentRevision
  assignmentLoading.value = true
  assignmentError.value = ''
  assignments.value = []
  try {
    const result = await fetchPersonAssignments(
      props.project,
      selectedPerson.value.id,
      assignmentPage.value
    )
    if (request === assignmentRevision) {
      assignments.value = result.results
      assignmentCount.value = result.count
    }
  } catch (error) {
    if (request === assignmentRevision) assignmentError.value = formatApiErrorFeedback(error)
  } finally {
    if (request === assignmentRevision) assignmentLoading.value = false
  }
}

function showPersonAssignments(person: IPerson) {
  selectedPerson.value = person
  assignmentPage.value = 1
  assignmentCount.value = 0
  showAssignments.value = true
  void loadAssignments()
}

function openProjectAssignment(item: PersonAssignment) {
  showAssignments.value = false
  emit('open-assignment', item)
}

function confirmRemove(item: PersonAssignment) {
  window.$dialog.warning({
    title: 'Remove project assignment?',
    content: `${selectedPerson.value?.name} · ${item.project_name} · ${item.panel_name || 'Project-wide'} ${item.panel_ata || ''} · ${item.role}. The person stays in the shared directory. ${assignmentRemovalNotice}`,
    positiveText: 'Remove assignment',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await removePersonAssignment(item)
        refreshAccess()
        if (assignments.value.length === 1 && assignmentPage.value > 1) assignmentPage.value--
        await loadAssignments()
      } catch (error) {
        showErrorMessage(formatApiErrorFeedback(error))
        return false
      }
    }
  })
}
</script>

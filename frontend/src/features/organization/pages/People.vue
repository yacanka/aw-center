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
        <span>{{ person.email }}</span>
        <n-flex size="small"
          ><n-button secondary size="small" @click="showPersonAssignments(person)"
            >View assignments</n-button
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
      <n-alert v-if="assignmentError" type="error">{{ assignmentError }}</n-alert>
      <n-list v-else-if="assignments.length">
        <n-list-item v-for="item in assignments" :key="item.id">
          <n-flex align="center">
            <n-button text type="primary" @click="openProjectAssignment(item)"
              >{{ item.project_name }} · {{ item.panel_name }}</n-button
            >
            <n-text>{{ item.role }} · {{ item.panel_ata || 'Panel-wide' }}</n-text>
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
  </n-modal>
  <PeoplePopup ref="peoplePopup" @saved="load" />
  <PeopleUpload ref="peopleUpload" :query="query" />
</template>
<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import {
  fetchPersonAssignments,
  removePersonAssignment,
  type PersonAssignment
} from '../api/organizationPeople'
import { formatApiError } from '@/shared/api/apiError'
import { provideOrganizationDirectory } from '../composables/organizationController'
import { useSessionStore } from '@/features/session/stores/session'
import type { IPerson } from '../models/orgs'
import PeoplePopup from '../components/PeoplePopup.vue'
import PeopleUpload from '../components/PeopleUpload.vue'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'

const props = defineProps<{ project: string }>()
const emit = defineEmits<{ 'open-assignment': [item: PersonAssignment] }>()
const store = provideOrganizationDirectory(props.project)
const session = useSessionStore()
const canManageDirectory = computed(
  () =>
    store.canManageProject(props.project) &&
    session.hasEffectiveRole('orgs', 'manage_people_directory')
)
const peoplePopup = ref<InstanceType<typeof PeoplePopup>>()
const peopleUpload = ref<InstanceType<typeof PeopleUpload>>()
const search = ref('')
const appliedSearch = ref('')
const page = ref(1)
const pageSize = ref(24)
const query = computed(() => ({
  page: page.value,
  page_size: pageSize.value,
  search: appliedSearch.value
}))
const error = ref('')
async function load() {
  const requested = query.value
  error.value = ''
  try {
    await store.fetchPeople(true, requested)
  } catch (e) {
    if (requested === query.value) error.value = formatApiError(e)
  }
}
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, (value) => {
  clearTimeout(timer)
  timer = setTimeout(() => {
    appliedSearch.value = value.trim()
    page.value = 1
  }, 250)
})
watch(query, load)
function changeSize(size: number) {
  pageSize.value = size
  page.value = 1
}
onMounted(load)
onBeforeUnmount(() => clearTimeout(timer))
function deletePerson(person: IPerson) {
  if (person.id === undefined) return
  const id = person.id
  window.$dialog.warning({
    title: 'Delete from shared directory?',
    content: `Delete ${person.name} from the shared people directory? Remove their project assignments first.`,
    positiveText: 'Delete person',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await store.deletePerson(id)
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
const assignmentError = ref('')
const assignmentPage = ref(1)
const assignmentCount = ref(0)
const assignmentLoading = ref(false)
let assignmentRevision = 0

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
    if (request === assignmentRevision) assignmentError.value = formatApiError(error)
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
    content: `${selectedPerson.value?.name} · ${item.project_name} · ${item.panel_name} · ${item.panel_ata || 'Panel-wide'} · ${item.role}. The person stays in the shared directory.`,
    positiveText: 'Remove assignment',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await removePersonAssignment(item)
        if (assignments.value.length === 1 && assignmentPage.value > 1) assignmentPage.value--
        await loadAssignments()
      } catch (error) {
        window.$message.error(formatApiError(error))
        return false
      }
    }
  })
}
</script>

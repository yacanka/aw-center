<template>
  <OrganizationDirectory
    class="people-directory"
    :title="errorText('Shared people directory', 'Ortak kişi dizini')"
    :description="''"
    :count="store.getPeople.length"
    :loading="store.isLoading"
    :error="error"
    :empty="
      search
        ? errorText('No people match your search.', 'Aramanızla eşleşen kişi yok.')
        : errorText('No people in the directory.', 'Dizinde henüz kişi yok.')
    "
    @retry="load"
  >
    <template v-if="canManageDirectory" #actions>
      <n-button @click="peopleUpload?.openModal()">
        <template #icon><ArrowUpload20Regular aria-hidden="true" /></template>
        {{ errorText('Import people', 'İçe aktar') }}
      </n-button>
      <n-button
        type="primary"
        @click="peoplePopup?.openModal({ person_id: '', name: '', email: '' }, 'new')"
        >{{ errorText('New person', 'Yeni kişi') }}</n-button
      >
    </template>
    <template #filters>
      <n-input
        v-model:value="search"
        clearable
        :maxlength="100"
        :placeholder="errorText('Find by name, ID or email', 'Ad, numara veya e-posta ara')"
        :input-props="{ 'aria-label': errorText('Find people', 'Kişi ara') }"
      >
        <template #prefix><n-icon :component="Search20Regular" aria-hidden="true" /></template>
      </n-input>
    </template>
    <template #records>
      <n-table class="people-table" :aria-label="errorText('People directory', 'Kişi dizini')">
        <colgroup>
          <col class="people-column-name" />
          <col class="people-column-email" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">{{ errorText('Person', 'Kişi') }}</th>
            <th scope="col">{{ errorText('Email', 'E-posta') }}</th>
            <th scope="col">{{ errorText('Actions', 'İşlemler') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="person in store.getPeople" :key="person.person_id">
            <td>
              <n-text strong>{{ person.name }}</n-text>
              <n-text class="people-secondary" depth="2">{{ person.person_id }}</n-text>
            </td>
            <td>
              <n-text>{{ person.email || '—' }}</n-text>
              <n-text v-if="canManageAccess" class="people-secondary" depth="2">{{
                person.username
                  ? '@' + person.username
                  : errorText('No linked account', 'Bağlı hesap yok')
              }}</n-text>
            </td>
            <td>
              <n-flex class="people-actions" align="center" :size="8">
                <n-button
                  class="people-assignments"
                  size="small"
                  @click="showPersonAssignments(person)"
                >
                  {{ errorText('View assignments', 'Sorumlulukları gör') }}
                </n-button>
                <n-dropdown
                  v-if="personActions.length"
                  trigger="click"
                  placement="bottom-end"
                  :show="openActionsFor === person.person_id"
                  :options="personActions"
                  :node-props="() => ({ role: 'menuitem' })"
                  :menu-props="() => ({ role: 'menu', 'aria-label': personActionsLabel(person) })"
                  @update:show="setPersonMenu(person.person_id, $event)"
                  @select="selectPersonAction($event, person)"
                >
                  <n-button
                    size="small"
                    quaternary
                    :aria-label="personActionsLabel(person)"
                    :aria-expanded="openActionsFor === person.person_id"
                    aria-haspopup="menu"
                  >
                    <template #icon
                      ><n-icon :component="MoreHorizontal20Regular" aria-hidden="true"
                    /></template>
                  </n-button>
                </n-dropdown>
              </n-flex>
            </td>
          </tr>
        </tbody>
      </n-table>
    </template>
    <template #pagination>
      <n-text class="people-count" depth="2">{{ peopleCount }}</n-text>
      <n-pagination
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
    <template v-if="canManageAssignments && selectedPerson" #footer>
      <n-button type="primary" @click="assignPerson">New assignment</n-button>
    </template>
  </n-modal>
  <PeoplePopup ref="peoplePopup" @saved="load" />
  <PeopleUpload ref="peopleUpload" :query="query" />
</template>
<script setup lang="ts">
import { ArrowUpload20Regular, MoreHorizontal20Regular, Search20Regular } from '@vicons/fluent'
import type { DropdownOption } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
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
import PeoplePopup from '../components/PeoplePopup.vue'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import PeopleUpload from '../components/PeopleUpload.vue'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'

const emit = defineEmits<{
  'open-assignment': [item: PersonAssignment]
  'assign-person': [person: IPerson]
  'manage-account': [person: IPerson]
}>()
const store = provideOrganizationDirectory()
const session = useSessionStore()
const refreshAccess = useRefreshAccess()
const canManageDirectory = computed(() => store.getProjects.some((p) => p.can_manage_people))
const canManageAccess = computed(() => store.getProjects.some((p) => p.can_manage_access))
const canManageAssignments = computed(() => store.getProjects.some((p) => p.can_manage))
const peoplePopup = ref<InstanceType<typeof PeoplePopup>>()
const peopleUpload = ref<InstanceType<typeof PeopleUpload>>()
const openActionsFor = ref<string | null>(null)
const personActions = computed<DropdownOption[]>(() => {
  const options: DropdownOption[] = []
  if (canManageAccess.value) options.push({ key: 'account', label: errorText('Account', 'Hesap') })
  if (canManageDirectory.value) {
    options.push(
      { key: 'edit', label: errorText('Edit', 'Düzenle') },
      { key: 'delete', label: errorText('Delete', 'Sil') }
    )
  }
  return options
})
const peopleCount = computed(() => {
  const count = store.peoplePagination.count
  return errorText(`${count} ${count === 1 ? 'person' : 'people'}`, `${count} kişi`)
})

function personActionsLabel(person: IPerson) {
  return errorText(`More actions for ${person.name}`, `${person.name} için diğer işlemler`)
}

function setPersonMenu(personId: string, open: boolean) {
  if (open) openActionsFor.value = personId
  else if (openActionsFor.value === personId) openActionsFor.value = null
}

function selectPersonAction(action: string | number, person: IPerson) {
  if (action === 'account' && canManageAccess.value) emit('manage-account', person)
  if (action === 'edit' && canManageDirectory.value) peoplePopup.value?.openModal(person, 'update')
  if (action === 'delete' && canManageDirectory.value) deletePerson(person)
}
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
function assignPerson() {
  const person = selectedPerson.value
  if (!person || !canManageAssignments.value) return
  showAssignments.value = false
  emit('assign-person', person)
}

async function loadAssignments() {
  if (!selectedPerson.value?.id) return
  const request = ++assignmentRevision
  assignmentLoading.value = true
  assignmentError.value = ''
  assignments.value = []
  try {
    const result = await fetchPersonAssignments(selectedPerson.value.id, assignmentPage.value)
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

<style scoped>
.people-directory {
  --organization-filter-width: 100%;
}

.people-table {
  table-layout: fixed;
  overflow-wrap: anywhere;
}

.people-column-name {
  width: 33%;
}

.people-column-email {
  width: 39%;
}

.people-secondary {
  display: block;
}

.people-count {
  margin-inline-end: auto;
}

@container (max-width: 650px) {
  .people-table :is(th, td) {
    padding-inline: 8px;
  }

  .people-column-name {
    width: 30%;
  }

  .people-column-email {
    width: 36%;
  }

  .people-assignments {
    max-width: 100%;
    height: auto;
    padding: 6px 8px;
    white-space: normal;
    line-height: inherit;
    text-align: start;
  }
}
</style>

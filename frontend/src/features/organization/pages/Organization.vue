<script setup lang="ts">
import { computed, provide, ref, shallowRef } from 'vue'
import { ChevronRight20Regular, Folder20Regular, Search20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import Unauthorized from '@/features/session/pages/Unauthorized.vue'
import type { PersonAssignment } from '../api/organizationPeople'
import type { IPerson } from '../models/orgs'
import AccountPopup from '../components/AccountPopup.vue'
import People from './People.vue'
import Responsibles from './Responsibles.vue'
import Panels from './Panels.vue'
import ContactsAccess from './ContactsAccess.vue'
import MailSettings from './MailSettings.vue'
import { fetchDirectory } from '../api/directory'
import { useOrganizationData } from '../composables/useOrganizationData'
import { organizationProjectsKey } from '../composables/organizationController'

import { viewPreferences } from '@/shared/utils/viewPreferences'
import { useSessionStore } from '@/features/session/stores/session'
const session = useSessionStore()
const prefs = viewPreferences(session.getUser.id, 'organization')
const previous = prefs.read()
const catalog = useProjectCatalogStore()
const theme = useThemeVars()
const projectSelectTheme = computed(() => {
  const { baseColor, borderColor, primaryColor, textColor2 } = theme.value
  const background = `light-dark(${baseColor}, transparent)`
  return {
    peers: {
      InternalSelection: {
        color: background,
        colorActive: background,
        border: `1px solid ${borderColor}`,
        borderHover: `1px solid ${primaryColor}`,
        arrowColor: textColor2
      }
    }
  }
})
const basicSections = ['Responsibles', 'Panels'] as const
const allSections = [...basicSections, 'Permissions', 'Email'] as const
type Section = (typeof allSections)[number]
const sectionLabels: Record<Section, string> = {
  Responsibles: 'Sorumluluklar',
  Panels: 'Paneller',
  Permissions: 'İzinler',
  Email: 'E-posta'
}
type Workspace = 'people' | 'project'
type ProjectAction = 'assignment' | 'account'
const workspace = ref<Workspace>('people')
const pendingAction = shallowRef<{ kind: ProjectAction; person: IPerson } | null>(null)
const assignmentPerson = shallowRef<IPerson | null>(null)
const accountPerson = shallowRef<IPerson | null>(null)
const selectedSection = ref<Section>(
  allSections.find((s) => s === previous.section) || 'Responsibles'
)
const chosen = ref('')
const recent = ref(previous.recent)
const projectSearch = ref('')
const initialPanel = ref<number | null>(null)
const { data, loading, error, load } = useOrganizationData(async () => {
  const [directory] = await Promise.all([fetchDirectory(), catalog.load()])
  return { projects: directory.projects ?? [], canManage: directory.can_manage }
})
const canConfigureProjects = computed(
  () => session.getUser.is_superuser && !session.getUser.dashboard_only
)
const projects = computed(() => {
  const readable = new Set(
    catalog.projects
      .filter((p) => p.capabilities.includes('certification') && p.roles.organization)
      .map((p) => p.slug)
  )
  return (
    data.value?.projects.filter(
      (p) => p.can_manage || p.can_manage_access || readable.has(p.slug)
    ) ?? []
  )
})
provide(organizationProjectsKey, projects)
const project = computed(() => {
  if (pendingAction.value) return undefined
  return projects.value.length === 1
    ? projects.value[0]
    : projects.value.find((p) => p.slug === chosen.value)
})
const pickerProjects = computed(() => {
  if (pendingAction.value?.kind === 'assignment') return projects.value.filter((p) => p.can_manage)
  if (pendingAction.value?.kind === 'account')
    return projects.value.filter((p) => p.can_manage_access)
  return projects.value
})
const suggestion = computed(() => projects.value.find((p) => p.slug === recent.value))
const matchingProjects = computed(() => {
  const query = projectSearch.value.trim().toLocaleLowerCase('tr')
  return pickerProjects.value.filter((item) =>
    [item.name, item.slug].some((part) => part.toLocaleLowerCase('tr').includes(query))
  )
})
const recentMatch = computed(() => matchingProjects.value.find((item) => item === suggestion.value))
const otherMatches = computed(() =>
  matchingProjects.value.filter((item) => item !== recentMatch.value)
)
const sections = computed<readonly Section[]>(() =>
  project.value?.can_manage_access ? allSections : basicSections
)
const section = computed(() =>
  sections.value.includes(selectedSection.value) ? selectedSection.value : 'Responsibles'
)
const options = computed(() => projects.value.map((p) => ({ label: p.name, value: p.slug })))

function setWorkspace(value: Workspace) {
  workspace.value = value
  pendingAction.value = null
  assignmentPerson.value = null
  accountPerson.value = null
  projectSearch.value = ''
}

function selectProject(slug: string | null) {
  if (slug && !pickerProjects.value.some((item) => item.slug === slug)) return
  const openingFromPicker = !project.value
  const action = pendingAction.value
  pendingAction.value = null
  assignmentPerson.value = null
  accountPerson.value = null
  initialPanel.value = null
  chosen.value = slug ?? ''
  projectSearch.value = ''
  if (!slug) return
  selectedSection.value = openingFromPicker ? 'Responsibles' : section.value
  if (action?.kind === 'assignment') assignmentPerson.value = action.person
  if (action?.kind === 'account') accountPerson.value = action.person
  recent.value = slug
  prefs.save({ recent: slug, section: section.value })
}
function beginProjectAction(kind: ProjectAction, person: IPerson) {
  setWorkspace('project')
  pendingAction.value = { kind, person }
  const [onlyProject] = pickerProjects.value
  if (onlyProject && pickerProjects.value.length === 1) selectProject(onlyProject.slug)
}

function selectSection(value: Section) {
  initialPanel.value = null
  selectedSection.value = value
  prefs.save({ recent: suggestion.value?.slug, section: value })
}
function openAssignment(item: PersonAssignment) {
  if (!projects.value.some((p) => p.slug === item.project)) return
  setWorkspace('project')
  selectProject(item.project)
  selectSection('Responsibles')
  initialPanel.value = item.panel
}
</script>
<template>
  <n-spin v-if="loading" aria-label="Loading organization projects" />
  <n-result v-else-if="error" status="warning" title="Project catalog unavailable">
    <template #footer><n-button @click="load">Retry</n-button></template>
  </n-result>
  <section v-else-if="projects.length" class="organization">
    <n-h1 class="organization-title">{{ errorText('Contact admin', 'Kişi Yönetimi') }}</n-h1>
    <n-radio-group
      class="organization-tabs organization-workspaces"
      :value="workspace"
      name="organization-workspace"
      role="radiogroup"
      :aria-label="errorText('Contact administration view', 'Kişi yönetimi görünümü')"
      @update:value="setWorkspace"
    >
      <n-radio-button value="people">{{
        errorText('People directory', 'Kişi Dizini')
      }}</n-radio-button>
      <n-radio-button value="project">{{
        errorText('Project organization', 'Proje Organizasyonu')
      }}</n-radio-button>
    </n-radio-group>
    <People
      v-if="workspace === 'people'"
      @open-assignment="openAssignment"
      @assign-person="beginProjectAction('assignment', $event)"
      @manage-account="beginProjectAction('account', $event)"
    />
    <div v-else class="organization-workspace">
      <n-card
        v-if="!project"
        class="organization-projects"
        :title="errorText('Select a project', 'Proje seçin')"
      >
        <n-space vertical :size="16">
          <n-text v-if="pendingAction" depth="2">{{
            pendingAction.kind === 'assignment'
              ? errorText(
                  `Choose a project for ${pendingAction.person.name}'s assignment.`,
                  `${pendingAction.person.name} için atama projesini seçin.`
                )
              : errorText(
                  `Choose a project context to manage ${pendingAction.person.name}'s account.`,
                  `${pendingAction.person.name} için hesap işleminin proje bağlamını seçin.`
                )
          }}</n-text>
          <n-input
            v-model:value="projectSearch"
            clearable
            :maxlength="100"
            :placeholder="errorText('Search by project name or code', 'Proje adı veya koduyla ara')"
            :input-props="{ 'aria-label': errorText('Find a project', 'Proje ara') }"
          >
            <template #prefix><n-icon :component="Search20Regular" aria-hidden="true" /></template>
          </n-input>
          <n-button
            v-if="recentMatch"
            class="organization-project-option"
            block
            secondary
            type="primary"
            @click="selectProject(recentMatch.slug)"
          >
            <template #icon><n-icon :component="Folder20Regular" aria-hidden="true" /></template>
            <span class="organization-project-label">
              <strong>{{ recentMatch.name }}</strong>
              <n-text depth="2">{{
                errorText('Last used project', 'Son kullanılan proje')
              }}</n-text>
            </span>
            <n-icon :component="ChevronRight20Regular" aria-hidden="true" />
          </n-button>
          <div v-if="otherMatches.length">
            <n-h3 class="organization-project-list-title">{{
              projectSearch.trim()
                ? errorText('Matching projects', 'Eşleşen projeler')
                : errorText('All projects', 'Tüm projeler')
            }}</n-h3>
            <div class="organization-project-grid">
              <n-button
                v-for="item in otherMatches"
                :key="item.slug"
                class="organization-project-option"
                block
                @click="selectProject(item.slug)"
              >
                <template #icon
                  ><n-icon :component="Folder20Regular" aria-hidden="true"
                /></template>
                <span class="organization-project-label">{{ item.name }}</span>
                <n-icon :component="ChevronRight20Regular" aria-hidden="true" />
              </n-button>
            </div>
          </div>
          <n-empty
            v-else-if="!recentMatch"
            :description="errorText('No matching projects.', 'Eşleşen proje yok.')"
          />
        </n-space>
      </n-card>
      <template v-else>
        <div class="organization-toolbar">
          <n-radio-group
            class="organization-tabs"
            :value="section"
            name="organization-section"
            role="radiogroup"
            :aria-label="errorText('Organization section', 'Kişi yönetimi bölümü')"
            @update:value="selectSection"
          >
            <n-radio-button v-for="item in sections" :key="item" :value="item">{{
              errorText(item, sectionLabels[item])
            }}</n-radio-button>
          </n-radio-group>
          <n-select
            class="organization-project-select"
            :value="project.slug"
            :options="options"
            :theme-overrides="projectSelectTheme"
            filterable
            :input-props="{
              'aria-label': errorText('Organization project', 'Kişi yönetimi projesi')
            }"
            @update:value="selectProject"
          />
        </div>
        <div :key="project.slug" class="organization-section">
          <Responsibles
            v-if="section === 'Responsibles'"
            :project="project.slug"
            :initial-panel="initialPanel"
            :new-assignment-for="assignmentPerson"
            @assignment-opened="assignmentPerson = null"
          />
          <Panels v-else-if="section === 'Panels'" :project="project.slug" />
          <ContactsAccess
            v-else-if="section === 'Permissions' && project.can_manage_access"
            :project="project.slug"
          />
          <MailSettings
            v-else-if="section === 'Email' && project.can_manage_access"
            :project="project"
          />
        </div>
        <AccountPopup
          v-if="accountPerson && project.can_manage_access"
          :project="project.slug"
          :person="accountPerson"
          @close="setWorkspace('people')"
        />
      </template>
    </div>
  </section>
  <n-result
    v-else-if="data?.canManage && !data.projects.length"
    status="info"
    :title="errorText('Contact admin', 'Kişi Yönetimi')"
    :description="
      errorText(
        'No active project has Certification enabled.',
        'Sertifikasyon özelliği açık olan etkin bir proje yok.'
      )
    "
  >
    <template #footer>
      <router-link
        v-if="canConfigureProjects"
        :to="{ name: 'projects' }"
        v-slot="{ href, navigate }"
        custom
      >
        <n-button tag="a" type="primary" :href="href" @click="navigate">
          {{ errorText('Manage projects', 'Projeleri yönet') }}
        </n-button>
      </router-link>
      <n-text v-else>
        {{
          errorText(
            'Ask a superuser to enable Certification.',
            'Bir sistem yöneticisinden Sertifikasyon özelliğini açmasını isteyin.'
          )
        }}
      </n-text>
    </template>
  </n-result>
  <Unauthorized v-else />
</template>
<style scoped>
.organization,
.organization-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  min-width: 0;
}
.organization-section {
  min-width: 0;
}
.organization-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}
.organization-toolbar .organization-tabs {
  flex: 1 1 28rem;
  min-width: 0;
  max-width: 52rem;
}
.organization-project-select {
  flex: 0 1 13rem;
  min-width: 0;
  margin-inline-start: auto;
}
.organization-title {
  margin: 0;
}
.organization-project-list-title {
  margin: 0 0 8px;
}
.organization-project-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
}
.organization-project-option {
  justify-content: flex-start;
  min-width: 0;
  min-height: 40px;
  height: auto;
  padding-block: 10px;
  text-align: start;
}
.organization-project-option :deep(.n-button__content) {
  flex: 1;
  min-width: 0;
  justify-content: space-between;
  gap: 8px;
}
.organization-project-label {
  display: grid;
  gap: 4px;
  min-width: 0;
  white-space: normal;
  line-height: inherit;
  overflow-wrap: anywhere;
}
.organization-tabs {
  display: flex;
  width: min(100%, 52rem);
}
.organization-tabs :deep(.n-radio-button) {
  flex: 1;
  text-align: center;
}
.organization-workspaces {
  width: min(100%, 31rem);
}
@media (max-width: 600px) {
  .organization-project-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .organization-tabs {
    height: auto;
    flex-wrap: wrap;
    row-gap: 8px;
  }
  .organization-tabs :deep(.n-radio-button) {
    flex: 1 0 auto;
    padding-inline: 8px;
  }
}
</style>

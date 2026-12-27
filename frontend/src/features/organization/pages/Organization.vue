<script setup lang="ts">
import { computed, provide, ref } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import Unauthorized from '@/features/session/pages/Unauthorized.vue'
import type { PersonAssignment } from '../api/organizationPeople'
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
const prefs = viewPreferences(useSessionStore().getUser.id, 'organization')
const previous = prefs.read()
const catalog = useProjectCatalogStore()
const theme = useThemeVars()
const basicSections = ['People', 'Responsibles', 'Panels'] as const
const allSections = [...basicSections, 'Permissions', 'Email'] as const
type Section = (typeof allSections)[number]
const selectedSection = ref<Section>(allSections.find((s) => s === previous.section) || 'People')
const chosen = ref('')
const recent = ref(previous.recent)
const initialPanel = ref<number | null>(null)
const { data, loading, error, load } = useOrganizationData(async () => {
  const [directory] = await Promise.all([fetchDirectory(), catalog.load()])
  return directory.projects ?? []
})
const projects = computed(() => {
  const readable = new Set(
    catalog.projects
      .filter((p) => p.capabilities.includes('organization') && p.roles.organization)
      .map((p) => p.slug)
  )
  return (
    data.value?.filter((p) => p.can_manage || p.can_manage_access || readable.has(p.slug)) ?? []
  )
})
provide(organizationProjectsKey, projects)
const project = computed(() =>
  projects.value.length === 1
    ? projects.value[0]
    : projects.value.find((p) => p.slug === chosen.value)
)
const suggestion = computed(() => projects.value.find((p) => p.slug === recent.value))
const sections = computed<readonly Section[]>(() =>
  project.value?.can_manage_access ? allSections : basicSections
)
const section = computed(() =>
  sections.value.includes(selectedSection.value) ? selectedSection.value : 'People'
)
const options = computed(() => projects.value.map((p) => ({ label: p.name, value: p.slug })))

function selectProject(slug: string) {
  initialPanel.value = null
  chosen.value = slug
  selectedSection.value = section.value
  recent.value = slug
  prefs.save({ recent: slug, section: section.value })
}
function selectSection(value: Section) {
  initialPanel.value = null
  selectedSection.value = value
  prefs.save({ recent: suggestion.value?.slug, section: value })
}
function openAssignment(item: PersonAssignment) {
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
    <header class="workspace-heading">
      <h1>Contact admin</h1>
      <label class="project-picker"
        >Project
        <n-select
          :value="project?.slug ?? null"
          placeholder="Select a project"
          :options="options"
          filterable
          :input-props="{ 'aria-label': 'Organization project' }"
          @update:value="selectProject"
        />
      </label>
    </header>
    <n-flex v-if="!project">
      <n-button v-for="item in projects" :key="item.slug" @click="selectProject(item.slug)">
        {{ item.name }}{{ suggestion === item ? ' · Last used' : '' }}
      </n-button>
    </n-flex>
    <template v-else>
      <n-radio-group
        :value="section"
        name="organization-section"
        aria-label="Organization section"
        @update:value="selectSection"
      >
        <n-radio-button v-for="item in sections" :key="item" :value="item">{{
          item
        }}</n-radio-button>
      </n-radio-group>
      <div :key="project!.slug">
        <People
          v-if="section === 'People'"
          :project="project.slug"
          @open-assignment="openAssignment"
        />
        <Responsibles
          v-else-if="section === 'Responsibles'"
          :project="project.slug"
          :initial-panel="initialPanel"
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
    </template>
  </section>
  <Unauthorized v-else />
</template>
<style scoped>
.organization {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  min-width: 0;
}
.workspace-heading {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
h1 {
  margin: 0;
  font-size: clamp(24px, 3vw, 32px);
  color: v-bind('theme.textColor1');
}
.project-picker {
  display: grid;
  gap: 4px;
  width: min(100%, 280px);
  color: v-bind('theme.textColor2');
}
@media (max-width: 600px) {
  .organization :deep(.n-radio-group) {
    display: flex;
    height: auto;
    flex-wrap: wrap;
    row-gap: 8px;
  }
  .organization :deep(.n-radio-button) {
    padding-inline: 8px;
  }
}
</style>

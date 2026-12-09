<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import Unauthorized from '@/features/session/pages/Unauthorized.vue'
import type { PersonAssignment } from '../api/organizationPeople'
import People from './People.vue'
import Responsibles from './Responsibles.vue'
import Panels from './Panels.vue'

const catalog = useProjectCatalogStore()
const theme = useThemeVars()
const sections = ['People', 'Responsibles', 'Panels'] as const
type Section = (typeof sections)[number]
const section = ref<Section>(
  sections.find((s) => s.toLowerCase() === localStorage.getItem('orgActiveTab')) || 'People'
)
const preferred = ref(
  localStorage.getItem('organizationProject') || localStorage.getItem('peopleActiveProject')
)
const initialPanel = ref<number | null>(null)
const projects = computed(() =>
  catalog.projects.filter((p) => p.capabilities.includes('organization') && p.roles.organization)
)
const project = computed(
  () => projects.value.find((p) => p.slug === preferred.value) || projects.value[0]
)
const options = computed(() => projects.value.map((p) => ({ label: p.name, value: p.slug })))

function selectProject(slug: string) {
  initialPanel.value = null
  preferred.value = slug
  localStorage.setItem('organizationProject', slug)
}
function selectSection(value: Section) {
  initialPanel.value = null
  section.value = value
  localStorage.setItem('orgActiveTab', value.toLowerCase())
}
function openAssignment(item: PersonAssignment) {
  selectProject(item.project)
  selectSection('Responsibles')
  initialPanel.value = item.panel
}
function load() {
  void catalog.load().catch(() => {
    /* The catalog publishes its error state. */
  })
}
onMounted(load)
</script>
<template>
  <n-spin
    v-if="catalog.status === 'unknown' || catalog.status === 'loading'"
    aria-label="Loading organization projects"
  />
  <n-result
    v-else-if="catalog.status === 'error'"
    status="warning"
    title="Project catalog unavailable"
  >
    <template #footer><n-button @click="load">Retry</n-button></template>
  </n-result>
  <section v-else-if="project" class="organization">
    <header class="workspace-heading">
      <h1>Organization</h1>
      <label class="project-picker"
        >Project
        <n-select
          :value="project.slug"
          :options="options"
          filterable
          :input-props="{ 'aria-label': 'Organization project' }"
          @update:value="selectProject"
        />
      </label>
    </header>
    <n-radio-group
      :value="section"
      name="organization-section"
      aria-label="Organization section"
      @update:value="selectSection"
    >
      <n-radio-button v-for="item in sections" :key="item" :value="item">{{ item }}</n-radio-button>
    </n-radio-group>
    <div :key="project.slug">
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
      <Panels v-else :project="project.slug" />
    </div>
  </section>
  <Unauthorized v-else />
</template>
<style scoped>
.organization {
  display: grid;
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
  .organization :deep(.n-radio-button) {
    padding-inline: 8px;
  }
}
</style>

<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref, watch } from 'vue'
import OrganizationDirectory from '../components/OrganizationDirectory.vue'
import { fetchDirectory } from '../api/directory'
import { useOrganizationData } from '../composables/useOrganizationData'

const { data, loading, error, load } = useOrganizationData(fetchDirectory)
const project = ref<string | null>(null)
const role = ref<string | null>(null)
const query = ref('')
const page = ref(1)
const pageSize = 24
const projects = computed(
  () => data.value?.projects?.map((p) => ({ value: p.slug, label: p.name })) ?? []
)
const roles = computed(() =>
  [...new Set(data.value?.results.map((p) => p.responsibility_role))]
    .sort()
    .map((value) => ({ value, label: value }))
)
const matches = computed(() => {
  const terms = query.value.trim().toLowerCase().split(/\s+/)
  return (
    data.value?.results.filter((item) => {
      if (project.value && item.project !== project.value) return false
      if (role.value && item.responsibility_role !== role.value) return false
      const fields = [
        item.name,
        item.email,
        item.project_name,
        item.project,
        item.panel_name,
        item.panel_ata ? 'ATA ' + item.panel_ata : item.panel ? 'Panel-wide' : 'Project-wide',
        item.responsibility_role
      ]
        .join(' ')
        .toLowerCase()
      return terms.every((term) => fields.includes(term))
    }) ?? []
  )
})
const displayed = computed(() =>
  matches.value.slice((page.value - 1) * pageSize, page.value * pageSize)
)
watch([query, project, role], () => (page.value = 1))
async function copyEmail(email: string) {
  try {
    await navigator.clipboard.writeText(email)
    window.$message.success('Email address copied.')
  } catch {
    window.$message.warning(
      errorText(
        'Copy unavailable. Select the address and copy it manually.',
        'Adres kopyalanamadı. Adresi seçip Ctrl+C ile kopyalayın.'
      )
    )
  }
}
</script>
<template>
  <OrganizationDirectory
    title="Panels &amp; Contacts"
    description="Find contacts by project, panel, ATA chapter or role."
    :loading="loading"
    :error="error"
    :count="matches.length"
    :empty="
      data?.results.length ? 'No contacts match these filters.' : 'No contacts have been assigned.'
    "
    @retry="load"
  >
    <template #filters>
      <n-grid responsive="self" cols="1 740:4" :x-gap="12" :y-gap="8" item-responsive>
        <n-gi span="1 740:2">
          <n-input
            v-model:value="query"
            clearable
            :maxlength="120"
            placeholder="Name, email, panel or ATA"
            :input-props="{ 'aria-label': 'Find contacts' }"
          />
        </n-gi>
        <n-gi
          ><n-select
            v-model:value="project"
            filterable
            clearable
            :options="projects"
            placeholder="All projects"
            :input-props="{ 'aria-label': 'Filter by project' }"
        /></n-gi>
        <n-gi
          ><n-select
            v-model:value="role"
            clearable
            :options="roles"
            placeholder="All roles"
            :input-props="{ 'aria-label': 'Filter by role' }"
        /></n-gi>
      </n-grid>
    </template>
    <n-list-item v-for="item in displayed" :key="item.id">
      <div class="record">
        <div>
          <strong>{{ item.name }}</strong
          ><small>{{ item.email || 'No email address' }}</small>
        </div>
        <div>
          <n-tag size="small" :bordered="false">{{ item.responsibility_role }}</n-tag>
          {{ item.project_name }}
          <small
            >{{ item.panel_name || 'Project-wide'
            }}{{ item.panel_ata ? ' · ATA ' + item.panel_ata : '' }}</small
          >
        </div>
        <n-button
          v-if="item.email"
          secondary
          size="small"
          :aria-label="'Copy email for ' + item.name"
          @click="copyEmail(item.email)"
          >Copy email</n-button
        >
      </div>
    </n-list-item>
    <template #pagination>
      <n-text depth="3"
        >{{ matches.length }} {{ matches.length === 1 ? 'assignment' : 'assignments' }}</n-text
      >
      <n-pagination
        v-if="matches.length > pageSize"
        v-model:page="page"
        :page-size="pageSize"
        :item-count="matches.length"
        :page-slot="3"
      />
    </template>
  </OrganizationDirectory>
</template>

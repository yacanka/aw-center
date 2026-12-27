<script setup lang="ts">
import { computed, ref } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { fetchAccountImpact, fetchPermissions, linkAccount } from '../api/directory'
import { useOrganizationData, useRefreshAccess } from '../composables/useOrganizationData'
import { accountOption, describePermissions } from '../models/administration'
import type { IPerson } from '../models/orgs'

const props = defineProps<{ person: IPerson; project: string }>()
const emit = defineEmits<{ saved: []; close: [] }>()
const refreshAccess = useRefreshAccess()
const { id, version } = props.person
const previous = props.person.user_id ?? null
const selected = ref<number | null>(previous)
const saving = ref(false)
const { data, error, loading, load } = useOrganizationData(async () => {
  if (id === undefined || version === undefined) throw new Error()
  const [{ users }, { projects }] = await Promise.all([
    fetchPermissions(props.project),
    fetchAccountImpact(props.project, id)
  ])
  const options = users.map(accountOption)
  if (previous !== null && !options.some((option) => option.value === previous))
    options.unshift({ value: previous, label: '@' + props.person.username })
  return { options, projects }
})
const changed = computed(() => previous !== selected.value)
async function save() {
  if (saving.value || !data.value || !changed.value || id === undefined || version === undefined)
    return
  saving.value = true
  try {
    await linkAccount(props.project, id, selected.value, version, data.value.projects)
    refreshAccess()
    window.$message.success('Account link updated.')
    emit('saved')
    emit('close')
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e))
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <n-modal
    :show="true"
    preset="card"
    class="app-modal"
    :title="'Account · ' + person.name"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
    @update:show="!$event && !saving && emit('close')"
  >
    <n-alert v-if="error" type="error">
      <ErrorMessage :message="error" />
      <n-button size="small" @click="load">Retry</n-button>
    </n-alert>
    <n-spin v-else-if="loading" aria-label="Loading account and projects" />
    <n-flex v-else-if="data" vertical>
      <n-text>Current account: {{ person.username ? '@' + person.username : 'None' }}</n-text>
      <n-select
        v-model:value="selected"
        :disabled="saving"
        filterable
        clearable
        :options="data.options"
        placeholder="No linked account"
        :input-props="{ 'aria-label': 'AW Center account' }"
      />
      <n-button
        v-if="previous !== null && selected !== null"
        :disabled="saving"
        secondary
        @click="selected = null"
        >Unlink account</n-button
      >
      <n-text
        >Assignments stay with this person. A linked account receives read access in the projects
        below.</n-text
      >
      <n-alert v-if="previous !== null && changed" type="warning">
        @{{ person.username }} will lose automatic read and all personal Certification permissions
        in these projects. Group permissions remain. Personal permissions do not transfer.
      </n-alert>
      <n-list v-if="data.projects.length">
        <n-list-item v-for="project in data.projects" :key="project.slug">
          <strong>{{ project.name }}</strong>
          <n-flex v-if="previous !== null" vertical size="small">
            <n-text>Personal permissions: {{ describePermissions(project.personal) }}</n-text>
            <n-text>Group permissions retained: {{ describePermissions(project.group) }}</n-text>
          </n-flex>
        </n-list-item>
      </n-list>
      <n-text v-else depth="3">No assigned projects.</n-text>
    </n-flex>
    <template #action>
      <n-flex justify="end">
        <n-button :disabled="saving" @click="emit('close')">Cancel</n-button>
        <n-button
          :type="selected === null ? 'error' : 'primary'"
          :loading="saving"
          :disabled="!data || !changed"
          @click="save"
          >{{
            selected === null
              ? 'Confirm unlink'
              : previous === null
                ? 'Link account'
                : 'Change account'
          }}</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>

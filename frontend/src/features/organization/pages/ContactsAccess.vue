<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { showErrorMessage } from '@/shared/services/notify'
import { useOrganizationData, useRefreshAccess } from '../composables/useOrganizationData'
import { fetchPermissions, savePermissions } from '../api/directory'
import {
  accountOption,
  describePermissions,
  permissions,
  permissionNames,
  type Permission
} from '../models/administration'

const props = defineProps<{ project: string }>()
const refreshAccess = useRefreshAccess()
const { data, error, loading, load } = useOrganizationData(() => fetchPermissions(props.project))
const kind = ref<'user' | 'group'>('user')
const selected = ref<number | null>(null)
const saving = ref(false)
const direct = ref<Permission[]>([])
const isUser = computed(() => kind.value === 'user')
const options = computed(() =>
  isUser.value
    ? data.value?.users.map(accountOption)
    : data.value?.groups.map((group) => ({ label: group.name, value: group.id }))
)
const grant = computed(() =>
  data.value?.grants.find(
    (row) =>
      selected.value !== null && (isUser.value ? row.user_id : row.group_id) === selected.value
  )
)
const automatic = computed(
  () => isUser.value && selected.value !== null && data.value?.automatic.includes(selected.value)
)
const inherited = computed(() =>
  isUser.value && selected.value !== null ? (data.value?.inherited[selected.value] ?? []) : []
)
const effective = computed<Permission[]>(() => [
  ...direct.value,
  ...inherited.value,
  ...(automatic.value ? ['read' as const] : [])
])
const modified = computed(() =>
  permissions.some(
    (key) => direct.value.includes(key) !== (grant.value?.permissions.includes(key) ?? false)
  )
)
watch(kind, () => (selected.value = null))
watch([selected, grant], () => {
  direct.value = [...(grant.value?.permissions ?? [])]
})
function toggle(key: Permission, enabled: boolean) {
  direct.value = enabled ? [...direct.value, key] : direct.value.filter((p) => p !== key)
}
async function save() {
  if (saving.value || selected.value === null || !modified.value) return
  saving.value = true
  try {
    const target = isUser.value ? { user_id: selected.value } : { group_id: selected.value }
    data.value = await savePermissions(
      props.project,
      target,
      direct.value,
      grant.value?.version ?? 0
    )
    refreshAccess()
    window.$message.success('Certification permissions saved.')
  } catch (e) {
    showErrorMessage(formatApiErrorFeedback(e))
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <n-card title="Certification permissions">
    <n-alert v-if="error" type="error">
      <ErrorMessage :message="error" />
      <n-button size="small" @click="load">Retry</n-button>
    </n-alert>
    <n-spin v-else-if="loading" aria-label="Loading permissions" />
    <n-flex v-else vertical size="large">
      <n-radio-group v-model:value="kind" aria-label="Permission recipient" :disabled="saving">
        <n-radio-button value="user">Account</n-radio-button>
        <n-radio-button value="group">Group</n-radio-button>
      </n-radio-group>
      <n-select
        v-model:value="selected"
        filterable
        clearable
        :disabled="saving"
        :options="options"
        :placeholder="isUser ? 'Select an account' : 'Select a group'"
        :input-props="{ 'aria-label': isUser ? 'Permission account' : 'Permission group' }"
      />
      <template v-if="selected !== null">
        <n-flex vertical>
          <strong>{{ isUser ? 'Personal permissions' : 'Group permissions' }}</strong>
          <n-flex size="large">
            <n-checkbox
              v-for="key in permissions"
              :key="key"
              :checked="direct.includes(key)"
              :disabled="saving"
              @update:checked="toggle(key, $event)"
              >{{ permissionNames[key] }}</n-checkbox
            >
          </n-flex>
        </n-flex>
        <n-flex v-if="isUser" vertical size="small">
          <n-text>Automatic from assignments: {{ automatic ? 'Read' : 'None' }}</n-text>
          <n-text>From groups: {{ describePermissions(inherited) }}</n-text>
          <n-text strong
            >Effective permissions{{ modified ? ' after saving' : '' }}:
            {{ describePermissions(effective) }}</n-text
          >
        </n-flex>
        <n-flex justify="end">
          <n-button
            :disabled="!modified || saving"
            @click="direct = [...(grant?.permissions ?? [])]"
            >Reset</n-button
          >
          <n-button type="primary" :disabled="!modified" :loading="saving" @click="save"
            >Save permissions</n-button
          >
        </n-flex>
      </template>
    </n-flex>
  </n-card>
</template>

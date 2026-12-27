<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { computed, ref } from 'vue'
import { NButton, NModal, NInput, NCheckbox, NAlert, NEmpty, useThemeVars } from 'naive-ui'
import { useUserAdministrationController } from '@/features/session/composables/userAdministrationController'
import type { IGroup } from '@/features/session/models/auth'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { roleDescription } from '@/features/session/services/userAccess'
import RoleBadge from './RoleBadge.vue'
import PermissionLabel from './PermissionLabel.vue'
const themeVars = useThemeVars()
const emit = defineEmits<{ changed: [] }>()
const store = useUserAdministrationController()
const show = ref(false)
const saving = ref(false)
const id = ref<number>()
const name = ref('')
const selected = ref<number[]>([])
const search = ref('')
const roleSearch = ref('')
const selectedOnly = ref(false)
const visibleRoles = computed(() =>
  store.getGroups.filter((group) =>
    group.name?.toLowerCase().includes(roleSearch.value.trim().toLowerCase())
  )
)
const ready = computed(() => store.groupsLoaded && store.permissionsLoaded)
const permissions = computed(() =>
  store.getPermissions.filter(
    (permission) =>
      (!selectedOnly.value || selected.value.includes(Number(permission.id))) &&
      `${permission.name} ${permission.content_type?.app_label} ${permission.codename}`
        .toLowerCase()
        .includes(search.value.trim().toLowerCase())
  )
)
const snapshot = ref<IGroup | null>(null)
const pending = ref(false)
const added = computed(() =>
  store.getPermissions.filter(
    (p) =>
      selected.value.includes(Number(p.id)) &&
      !snapshot.value?.permissions?.some((old) => old.id === p.id)
  )
)
const removed = computed(() =>
  (snapshot.value?.permissions || []).filter((p) => !selected.value.includes(Number(p.id)))
)

async function load(group: IGroup) {
  if (pending.value) return
  pending.value = true
  try {
    return await store.loadGroup(Number(group.id))
  } catch (error) {
    showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    pending.value = false
  }
}
async function edit(group?: IGroup) {
  if (group) {
    group = await load(group)
    if (!group) return
  }
  snapshot.value = group || null
  id.value = group?.id
  name.value = group?.name || ''
  selected.value = (group?.permissions || []).map((permission) => Number(permission.id))
  search.value = ''
  selectedOnly.value = false
  show.value = true
}
function toggle(value: number, checked: boolean) {
  selected.value = checked
    ? [...new Set([...selected.value, value])]
    : selected.value.filter((id) => id !== value)
}
async function save() {
  if (!name.value.trim() || !ready.value || saving.value) return
  saving.value = true
  try {
    await store.saveGroup(id.value, name.value.trim(), selected.value, snapshot.value?.version)
    show.value = false
    emit('changed')
  } catch {
    /* The controller reports errors and the draft stays open. */
  } finally {
    saving.value = false
  }
}
async function remove(item: IGroup) {
  const group = await load(item)
  if (!group) return
  window.$dialog.warning({
    title: `Delete ${group.name}?`,
    content: `${group.member_count} members. Permissions removed from this role: ${(group.permissions || []).map((p) => `${p.name} (${group.other_role_members?.[String(p.id)] || 0} members also inherit it through another role)`).join(', ') || 'None'}. Direct permissions are preserved.`,
    positiveText: 'Delete role',
    negativeText: 'Cancel',
    onPositiveClick: async () => {
      try {
        await store.deleteGroup(Number(group.id), group.version)
        emit('changed')
      } catch {
        return false
      }
    }
  })
}
async function reload() {
  await Promise.allSettled([store.fetchGroups(), store.fetchPermissions()])
}
</script>
<template>
  <section class="role-manager">
    <header>
      <div>
        <h2>Shared roles</h2>
        <p>Changes to a shared role apply to all its members.</p>
      </div>
      <n-button :disabled="!ready" @click="edit()">Create role</n-button>
    </header>
    <n-alert v-if="!ready" type="warning"
      >Role catalogs are unavailable or still loading.
      <n-button text @click="reload">Retry</n-button></n-alert
    >
    <n-input
      v-if="store.getGroups.length"
      v-model:value="roleSearch"
      clearable
      placeholder="Find a role"
      :input-props="{ 'aria-label': 'Find a role' }"
      class="role-search"
    />
    <div class="role-grid">
      <article v-for="group in visibleRoles" :key="group.id">
        <RoleBadge :group="group" />
        <p v-if="group.is_builtin">{{ roleDescription(group) }}</p>
        <p v-else>{{ group.permissions?.length || 0 }} permissions</p>
        <div v-if="!group.is_builtin" class="role-actions">
          <n-button size="small" :disabled="!ready" @click="edit(group)">Edit role</n-button
          ><n-button size="small" quaternary type="error" :disabled="!ready" @click="remove(group)"
            >Delete</n-button
          >
        </div>
      </article>
    </div>
    <n-empty v-if="ready && !store.getGroups.length" description="No shared roles yet" />
    <n-empty v-else-if="ready && !visibleRoles.length" description="No matching roles" />
    <n-modal
      v-model:show="show"
      preset="dialog"
      :title="id ? 'Edit shared role' : 'Create shared role'"
      class="app-modal app-modal--large"
      :style="{ width: 'min(960px, calc(100vw - 2 * var(--app-modal-gutter)))' }"
      :show-icon="false"
      :mask-closable="!saving"
      :closable="!saving"
      :close-on-esc="!saving"
    >
      <div class="role-form">
        <n-alert v-if="id" type="warning" :bordered="false"
          >{{ snapshot?.member_count }} members · Added:
          {{ added.map((p) => p.name).join(', ') || 'None' }}
          <div>Removed: {{ removed.map((p) => p.name).join(', ') || 'None' }}</div>
          <div v-for="p in removed" :key="p.id">
            {{ p.name }}: {{ snapshot?.other_role_members?.[String(p.id)] || 0 }} members also
            inherit this permission through another role.
          </div>
        </n-alert>
        <label
          >Role name<n-input
            v-model:value="name"
            :maxlength="150"
            :disabled="saving"
            placeholder="Enter a role name"
        /></label>
        <label
          >Find permissions<n-input
            v-model:value="search"
            clearable
            placeholder="Search permissions or modules"
        /></label>
        <n-checkbox v-model:checked="selectedOnly"
          >Show selected only ({{ selected.length }})</n-checkbox
        >
        <div class="role-permissions">
          <label v-for="permission in permissions" :key="permission.id"
            ><n-checkbox
              :checked="selected.includes(Number(permission.id))"
              :disabled="saving"
              :aria-label="permission.name"
              @update:checked="
                (checked: boolean) => toggle(Number(permission.id), checked)
              " /><PermissionLabel :permission="permission" /></label
          ><n-empty v-if="!permissions.length" description="No matching permissions" />
        </div>
      </div>
      <template #action
        ><n-button :disabled="saving" @click="show = false">Cancel</n-button
        ><n-button
          type="primary"
          :loading="saving"
          :disabled="!name.trim() || !ready"
          @click="save"
          >{{ id ? 'Save role for all members' : 'Create role' }}</n-button
        ></template
      >
    </n-modal>
  </section>
</template>
<style scoped>
.role-manager {
  margin-top: 28px;
}
header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 20px;
}
h2 {
  margin: 0;
  font-size: 19px;
}
p {
  color: v-bind('themeVars.textColor3');
  margin: 8px 0 16px;
  font-size: 13px;
}
header p {
  margin-bottom: 0;
}
.role-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  gap: 12px;
}
.role-search {
  max-width: 32rem;
  margin-bottom: 16px;
}
article {
  border: 1px solid v-bind('themeVars.borderColor');
  padding: 20px;
  min-width: 0;
}
.role-actions {
  display: flex;
  gap: 8px;
}
.role-form {
  display: grid;
  gap: 16px;
  padding-top: 12px;
}
.role-form > label {
  display: grid;
  gap: 6px;
}
.role-permissions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  align-content: start;
  column-gap: 20px;
  max-height: min(42vh, 400px);
  overflow: auto;
}
.role-permissions > label {
  display: flex;
  gap: 10px;
  padding: 10px 0;
  align-items: center;
  border-bottom: 1px solid v-bind('themeVars.dividerColor');
}
</style>

<template>
  <n-modal
    v-model:show="showModal"
    preset="dialog"
    :title="`Manage ${user.username || 'user'}`"
    :style="{ width: 'min(1120px, calc(100vw - 2 * var(--app-modal-gutter)))' }"
    :mask-closable="!saving"
    :closable="!saving"
    :close-on-esc="!saving"
    class="app-modal app-modal--large user-editor"
    :show-icon="false"
  >
    <n-text depth="3">{{ user.email || 'No email address' }}</n-text>
    <n-alert v-if="!canManageAccess" type="info" :bordered="false"
      >You can edit profile details. A superuser must change roles and account access.</n-alert
    >
    <n-form ref="formRef" :model="user" :rules="rules" class="account-form">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="12" path="groups" label="System roles">
          <n-select
            v-model:value="user.groups"
            multiple
            filterable
            :disabled="!groupsReady || !canManageAccess || saving"
            clearable
            :options="groupOptions"
            :input-props="{ 'aria-label': 'System roles' }"
            placeholder="Find roles to assign"
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 600:6" path="first_name" label="First Name">
          <n-input
            v-model:value="user.first_name"
            aria-label="First name"
            :disabled="saving"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 600:6" path="last_name" label="Last Name">
          <n-input
            v-model:value="user.last_name"
            aria-label="Last name"
            :disabled="saving"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
        <n-form-item-gi v-if="canManageAccess" span="12" label="Account access">
          <div class="account-controls">
            <n-checkbox
              v-model:checked="user.is_active"
              :disabled="saving || user.id === currentUserId || user.is_superuser"
              >Active account</n-checkbox
            >
            <n-checkbox
              v-model:checked="user.is_staff"
              :disabled="saving || user.id === currentUserId || user.is_superuser"
              >Administrator</n-checkbox
            >
            <p>
              Inactive accounts cannot sign in. Administrators still need the relevant permissions.
            </p>
          </div>
        </n-form-item-gi>
      </n-grid>
      <section v-if="canManageAccess && jiraGrants.length" aria-label="JIRA applications">
        <h4>JIRA applications</h4>
        <n-space vertical>
          <n-text depth="3">
            All tools are visible after connecting. Select the tools this user can use. Publishing
            meeting tasks also requires Meeting Minutes. Managing templates also requires Documents.
          </n-text>
          <n-text v-if="user.is_superuser">Superusers have access to every tool.</n-text>
          <n-flex v-else :size="[20, 10]">
            <n-checkbox
              v-for="grant in jiraGrants"
              :key="grant.id"
              :checked="user.user_permissions?.includes(grant.id)"
              :disabled="!permissionsReady || saving"
              @update:checked="(checked: boolean) => togglePermission(grant.id, checked)"
              >{{ grant.label }}
              <n-tag v-if="inheritedIds.has(grant.id)" size="small" :bordered="false"
                >Via role</n-tag
              >
            </n-checkbox>
          </n-flex>
          <n-text v-if="jiraGrants.some((grant) => inheritedIds.has(grant.id))" depth="3">
            Checkboxes control direct grants. Access via a role stays active until the role is
            changed.
          </n-text>
        </n-space>
      </section>
      <n-collapse v-if="canManageAccess" :key="user.id" class="direct-permissions">
        <n-collapse-item name="permissions">
          <template #header="{ collapsed }">
            <n-button text :aria-expanded="!collapsed"
              >Direct permissions ({{ otherGrantCount }})</n-button
            >
          </template>
          <div class="permission-editor">
            <n-input
              v-model:value="permissionSearch"
              placeholder="Search permissions or modules"
              clearable
            />
            <n-text depth="3"
              >{{ otherGrantCount }} other direct permissions selected. Role permissions remain
              active when a direct assignment is removed.</n-text
            >
            <div class="permission-options">
              <div v-for="section in permissionSections" :key="section.module">
                <h4>{{ section.module }}</h4>
                <div
                  v-for="permission in section.permissions"
                  :key="permission.id"
                  class="permission-option"
                >
                  <n-checkbox
                    :checked="user.user_permissions?.includes(Number(permission.id))"
                    :disabled="!permissionsReady || saving"
                    :aria-label="permission.name"
                    @update:checked="
                      (checked: boolean) => togglePermission(Number(permission.id), checked)
                    "
                  />
                  <PermissionLabel :permission="permission" />
                  <n-tag
                    v-if="inheritedIds.has(Number(permission.id))"
                    size="small"
                    :bordered="false"
                    >Via role</n-tag
                  >
                </div>
              </div>
              <n-empty v-if="!permissionSections.length" description="No matching permissions" />
            </div>
          </div>
        </n-collapse-item>
      </n-collapse>
    </n-form>
    <n-alert
      v-if="canManageAccess && changes.length"
      type="warning"
      title="Access changes"
      role="status"
    >
      <div v-for="change in changes" :key="change">{{ change }}</div>
    </n-alert>
    <ProjectAccess :user="user" class="editor-projects" />

    <template #action>
      <n-button
        type="primary"
        :loading="saving"
        :disabled="canManageAccess && !permissionsReady"
        @click="updateDatabase"
        >Save changes</n-button
      >
      <n-button :disabled="saving" @click="closeModal">Cancel</n-button>
    </template>
  </n-modal>
</template>

<style scoped>
:global(.n-dialog.user-editor) {
  display: flex;
  flex-direction: column;
}
:global(.user-editor .n-dialog__content) {
  min-height: 0;
  overflow: auto;
}
.account-form {
  margin-top: 16px;
}
.account-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.account-controls p {
  width: 100%;
  margin: 0;
  color: v-bind('themeVars.textColor3');
  font-size: 12px;
}
.direct-permissions,
.editor-projects {
  border-top: 1px solid v-bind('themeVars.dividerColor');
  padding-top: 16px;
  margin-block: 16px;
}
.permission-editor {
  width: 100%;
  display: grid;
  gap: 12px;
}
.permission-options {
  max-height: 380px;
  overflow-y: auto;
}
.permission-option {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 0;
}
h4 {
  margin: 16px 0 8px;
}
</style>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { NCheckbox, NAlert, useThemeVars } from 'naive-ui'
import ProjectAccess from './ProjectAccess.vue'
import PermissionLabel from './PermissionLabel.vue'
import { jiraPermissions } from '@/features/session/models/jiraAccess'
import type { IPermission } from '@/features/session/models/auth'
import { IUser } from '@/features/session/models/auth'
import { useUserAdministrationController } from '@/features/session/composables/userAdministrationController'
import { FormRules, NModal } from 'naive-ui'
import { validateForm } from '@/shared/composables/forms'

const themeVars = useThemeVars()
const props = withDefaults(defineProps<{ canManageAccess?: boolean; currentUserId?: number }>(), {
  canManageAccess: false
})
const rules: FormRules = {}

const formRef = ref()
const showModal = ref(false)
const saving = ref(false)
const user = ref<IUser>({})
const permissionSearch = ref('')
const store = useUserAdministrationController()
const permissionsReady = computed(() => store.permissionsLoaded)
const groupsReady = computed(() => store.groupsLoaded)
const groupOptions = computed(() =>
  (groupsReady.value ? store.getGroups : user.value.group_details || []).map((group) => ({
    label: String(group.name),
    value: Number(group.id)
  }))
)
const inheritedIds = computed(
  () =>
    new Set(
      store.getGroups
        .filter((group) => user.value.groups?.includes(Number(group.id)))
        .flatMap((group) => (group.permissions || []).map((permission) => Number(permission.id)))
    )
)
const jiraGrants = computed(() =>
  jiraPermissions.flatMap(({ label, permission }) => {
    const match = store.getPermissions.find(
      (item) => item.content_type?.app_label === 'integrations' && item.codename === permission
    )
    return match?.id ? [{ label, id: Number(match.id) }] : []
  })
)
const otherGrantCount = computed(
  () =>
    user.value.user_permissions?.filter((id) => !jiraGrants.value.some((grant) => grant.id === id))
      .length ?? 0
)
const permissionSections = computed(() => {
  const sections = new Map<string, IPermission[]>()
  const search = permissionSearch.value.trim().toLowerCase()
  for (const permission of store.getPermissions) {
    if (jiraGrants.value.some((grant) => grant.id === Number(permission.id))) continue
    const module = permission.content_type?.app_label || 'Other'
    if (!`${module} ${permission.name} ${permission.codename}`.toLowerCase().includes(search))
      continue
    if (!sections.has(module)) sections.set(module, [])
    sections.get(module)!.push(permission)
  }
  return [...sections].map(([module, permissions]) => ({ module, permissions }))
})

function togglePermission(id: number, checked: boolean) {
  const selected = new Set(user.value.user_permissions)
  if (checked) selected.add(id)
  else selected.delete(id)
  user.value.user_permissions = [...selected]
}

const original = ref<IUser>({})
const changes = computed(() => {
  const result: string[] = []
  function diff(
    label: string,
    before: number[] = [],
    after: number[] = [],
    name: (id: number) => string
  ) {
    for (const id of after) if (!before.includes(id)) result.push('Add ' + label + ' · ' + name(id))
    for (const id of before)
      if (!after.includes(id)) result.push('Remove ' + label + ' · ' + name(id))
  }
  diff(
    'role',
    original.value.groups,
    user.value.groups,
    (id) => groupOptions.value.find((group) => group.value === id)?.label || String(id)
  )
  diff(
    'direct permission',
    original.value.user_permissions,
    user.value.user_permissions,
    (id) => store.getPermissions.find((item) => Number(item.id) === id)?.name || String(id)
  )
  if (original.value.is_staff !== user.value.is_staff)
    result.push(user.value.is_staff ? 'Grant administrator access' : 'Remove administrator access')
  if (original.value.is_active !== user.value.is_active)
    result.push(user.value.is_active ? 'Activate account' : 'Deactivate account')
  return result
})

function openModal(value: IUser) {
  user.value = {
    ...value,
    groups: [...(value.groups || [])],
    user_permissions: [
      ...(value.user_permissions ||
        (value.permissions || []).map((permission) => Number(permission.id)))
    ]
  }
  original.value = {
    ...user.value,
    groups: [...(user.value.groups ?? [])],
    user_permissions: [...(user.value.user_permissions ?? [])]
  }
  permissionSearch.value = ''
  showModal.value = true
}

function closeModal() {
  showModal.value = false
}

async function updateDatabase() {
  if (!(await validateForm(formRef.value))) return
  if (user.value.id === undefined) throw new Error('Cannot update a user without an ID.')
  saving.value = true
  try {
    await store.updateUser(user.value.id, {
      first_name: user.value.first_name,
      last_name: user.value.last_name,
      ...(props.canManageAccess
        ? {
            ...(groupsReady.value ? { groups: user.value.groups } : {}),
            user_permissions: user.value.user_permissions,
            ...(user.value.id !== props.currentUserId && !user.value.is_superuser
              ? { is_active: user.value.is_active, is_staff: user.value.is_staff }
              : {})
          }
        : {})
    })
    closeModal()
  } catch {
    // The controller displays the API error; retain the draft for correction.
  } finally {
    saving.value = false
  }
}

defineExpose({ openModal })
</script>

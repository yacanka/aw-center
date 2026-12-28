<script setup lang="ts">
import { Bookmark20Regular, ChevronDown20Regular } from '@vicons/fluent'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSessionStore } from '@/features/session/stores/session'
import { DASHBOARD_FILTER_KEYS, compdocDashboardFilters } from '../api/compdocQuickFilters'
import type { useCompdocRemoteTable } from '../composables/remoteTable'

type Table = ReturnType<typeof useCompdocRemoteTable>
type View = { name: string; scope: Record<string, string> } & ReturnType<Table['snapshotView']>
const props = defineProps<{ project: string; table: Table }>()
const session = useSessionStore()
const route = useRoute()
const router = useRouter()
const storageKey = computed(
  () => session.getUser.id && `compdocs>views>${session.getUser.id}>${props.project}`
)
const views = ref<View[]>([])
const selected = ref<string | null>(null)
const name = ref('')
const open = ref(false)
watch(
  storageKey,
  (key) => {
    open.value = false
    selected.value = null
    name.value = ''
    views.value = []
    try {
      const stored = key ? JSON.parse(localStorage.getItem(key) || '[]') : []
      if (Array.isArray(stored))
        views.value = stored.filter(
          (v) =>
            v &&
            typeof v.name === 'string' &&
            v.filters &&
            typeof v.filters === 'object' &&
            !Array.isArray(v.filters) &&
            (v.ordering === null || typeof v.ordering === 'string') &&
            v.scope &&
            typeof v.scope === 'object'
        )
    } catch {
      /* Ignore damaged preferences on this device. */
    }
  },
  { immediate: true, flush: 'sync' }
)

function persist(updated: View[]) {
  if (!storageKey.value) return false
  try {
    localStorage.setItem(storageKey.value, JSON.stringify(updated))
    views.value = updated
    return true
  } catch {
    window.$message.error(
      errorText(
        'Could not save views on this device. Check browser storage permissions.',
        'Görünümler bu cihaza kaydedilemedi. Tarayıcının depolama izinlerini kontrol edin.'
      )
    )
    return false
  }
}
function save() {
  const label = name.value.trim()
  if (!label) return
  if (views.value.some((v) => v.name === label)) {
    window.$message.error(
      errorText('Use a different view name.', 'Farklı bir görünüm adı kullanın.')
    )
    return
  }
  if (
    persist([
      ...views.value,
      { name: label, ...props.table.snapshotView(), scope: compdocDashboardFilters(route.query) }
    ])
  ) {
    selected.value = label
    name.value = ''
  }
}
async function apply() {
  const view = views.value.find((v) => v.name === selected.value)
  const key = storageKey.value
  if (!view) return
  const query = { ...route.query }
  DASHBOARD_FILTER_KEYS.forEach((k) => delete query[k])
  await router.replace({ query: { ...query, ...compdocDashboardFilters(view.scope) } })
  if (storageKey.value !== key) return
  props.table.applyView(view)
  open.value = false
}
</script>

<template>
  <n-button v-if="storageKey" aria-haspopup="dialog" @click="open = true"
    ><template #icon><Bookmark20Regular /></template>Saved views
    <n-icon style="margin-left: 6px"><ChevronDown20Regular /></n-icon
  ></n-button>
  <n-modal
    v-model:show="open"
    preset="card"
    title="Personal views on this device"
    class="app-modal"
  >
    <n-space vertical>
      <n-input
        v-model:value="name"
        maxlength="80"
        placeholder="Name this filter and sort order"
        @keyup.enter="save"
      />
      <n-button size="small" :disabled="!name.trim()" @click="save">Save current view</n-button>
      <n-select
        v-model:value="selected"
        placeholder="Select a project view"
        :options="views.map((v) => ({ label: v.name, value: v.name }))"
      />
      <n-flex
        ><n-button :disabled="!selected" @click="apply">Apply</n-button
        ><n-button
          :disabled="!selected"
          @click="persist(views.filter((v) => v.name !== selected)) && (selected = null)"
          >Remove</n-button
        ></n-flex
      >
    </n-space>
  </n-modal>
</template>

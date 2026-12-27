<template>
  <n-modal
    v-model:show="showModal"
    preset="card"
    :title="popupMode === 'new' ? 'New assignment' : 'Edit assignment'"
    class="app-modal"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
  >
    <n-form :disabled="saving" ref="formRef" :model="person" :rules="rules">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="0:12 640:4" path="project" label="Project">
          <n-select
            v-model:value="person.project"
            :options="projectOptions"
            placeholder="Select Project"
            disabled
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:5" path="panel" label="Panel">
          <n-select
            v-model:value="person.panel"
            @update:value="person.ata_chapter = null"
            :options="panelOptions"
            placeholder="Select Panel"
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:3" path="responsibility_role" label="Role">
          <n-select
            v-model:value="person.responsibility_role"
            :options="titleOptions"
            placeholder="Select role"
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" path="ata_chapter" label="ATA scope">
          <n-select
            v-model:value="person.ata_chapter"
            :options="chapterOptions"
            clearable
            :disabled="!person.panel"
            placeholder="Panel-wide"
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" path="person_id" label="Person">
          <n-search
            v-model:value="personSearchText"
            default-mod="name"
            placeholder="Search People by ID, name, or email"
            @select="selectDirectoryPerson"
          />
        </n-form-item-gi>
      </n-grid>
    </n-form>

    <template #action
      ><n-flex justify="end"
        ><n-button :disabled="saving" @click="showModal = false">Cancel</n-button
        ><n-button type="primary" :loading="saving" @click="save">Save</n-button></n-flex
      ></template
    >
  </n-modal>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { type FormInst, type FormRules } from 'naive-ui'
import type { IResponsible, IPerson } from '../models/orgs'
import { useOrganizationController } from '../composables/organizationController'
import { validateForm } from '@/shared/composables/forms'
import NSearch from './NSearch.vue'

const orgsStore = useOrganizationController()
const emit = defineEmits<{ saved: [] }>()
const saving = ref(false)
const showModal = ref(false)
const popupMode = ref<'new' | 'update'>('new')
const formRef = ref<FormInst | null>(null)
const requiredRule = { required: true, trigger: 'blur' } as const
const rules = ref<FormRules>({
  panel: [{ ...requiredRule, type: 'number' }],
  responsibility_role: [requiredRule],
  person_id: [requiredRule]
})

const person = ref<IResponsible>({} as IResponsible)
const projectOptions = computed(() =>
  orgsStore.getProjects.map((p) => ({ label: p.name, value: p.slug }))
)
const personSearchText = ref('')
const panelOptions = computed(() =>
  orgsStore.getPanels.flatMap((p) => (p.id === undefined ? [] : [{ label: p.name, value: p.id }]))
)
const chapterOptions = computed(
  () =>
    orgsStore.getPanels
      .find((panel) => panel.id === person.value.panel)
      ?.ata_chapters?.flatMap((chapter) =>
        chapter.id === undefined ? [] : [{ label: chapter.ata, value: chapter.id }]
      ) ?? []
)

const titleOptions = [
  { value: 'AS', label: 'AS' },
  { value: 'CVE', label: 'CVE' },
  { value: 'IPT', label: 'IPT' },
  { value: 'SSB', label: 'SSB' },
  { value: 'Air Force', label: 'Air Force' },
  { value: 'PSK', label: 'PSK' },
  { value: 'PCE', label: 'PCE' }
]

function selectDirectoryPerson(selectedPerson: IPerson | null): void {
  person.value.person_id = selectedPerson?.person_id ?? ''
}

function openModal(value: IResponsible, mode: 'new' | 'update') {
  popupMode.value = mode
  person.value = { ...value }
  if (mode === 'new' && !value.panel && panelOptions.value.length === 1)
    person.value.panel = panelOptions.value[0].value
  personSearchText.value = value.name
  showModal.value = true
}
async function save() {
  if (saving.value) return
  saving.value = true
  try {
    if (!(await validateForm(formRef.value))) return
    if (popupMode.value === 'new') await orgsStore.createResponsible(person.value)
    else if (person.value.id !== undefined)
      await orgsStore.updateResponsible(person.value.id, person.value)
    showModal.value = false
    emit('saved')
  } catch {
    /* The API reports the error and the draft stays open. */
  } finally {
    saving.value = false
  }
}
defineExpose({ openModal })
</script>

<template>
  <n-modal
    v-model:show="showModal"
    preset="card"
    :title="popupMode === 'new' ? 'New panel' : 'Edit panel'"
    class="app-modal"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
  >
    <PanelReferences
      v-if="chapterInUse && panel.id"
      :project="orgsStore.project"
      :panel-id="panel.id"
      chapter
    />
    <n-form :disabled="saving" ref="formRef" :model="panel" :rules="rules">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="12" path="project" label="Project">
          <n-select
            v-model:value="panel.project"
            :options="projectOptions"
            placeholder="Select Project"
            disabled
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" path="name" label="Name">
          <n-input v-model:value="panel.name" @keydown.enter.prevent />
        </n-form-item-gi>
        <n-form-item-gi span="12" label="ATA chapters">
          <n-dynamic-input
            v-model:value="chapters"
            :on-create="() => ({ ata: '' })"
            create-button-label="Add ATA chapter"
          >
            <template #default="{ value }">
              <n-input
                v-model:value="value.ata"
                placeholder="ATA chapter"
                aria-label="ATA chapter"
              />
            </template>
          </n-dynamic-input>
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
import type { IPanel, PanelAtaChapter } from '../models/orgs'
import { useOrganizationController } from '../composables/organizationController'
import { validateForm } from '@/shared/composables/forms'
import { getApiErrorCode } from '@/shared/api/apiError'
import PanelReferences from './PanelReferences.vue'

const orgsStore = useOrganizationController()
const emit = defineEmits<{ saved: [] }>()
const saving = ref(false)
const chapterInUse = ref(false)
const showModal = ref(false)
const popupMode = ref<'new' | 'update'>('new')
const formRef = ref<FormInst | null>(null)
const rules = ref<FormRules>({
  name: [
    {
      required: true,
      trigger: 'blur'
    }
  ]
})

const panel = ref<IPanel>({} as IPanel)
const projectOptions = computed(() =>
  orgsStore.getProjects.map((p) => ({ label: p.name, value: p.slug }))
)
const chapters = ref<PanelAtaChapter[]>([])

function openModal(value: IPanel, mode: 'new' | 'update') {
  chapterInUse.value = false
  popupMode.value = mode
  panel.value = { ...value }
  chapters.value = (value.ata_chapters ?? (value.ata ? [{ ata: value.ata }] : [])).map(
    ({ ata }) => ({ ata })
  )
  showModal.value = true
}
async function save() {
  if (saving.value) return
  saving.value = true
  try {
    if (!(await validateForm(formRef.value))) return
    if (popupMode.value === 'new')
      await orgsStore.createPanel({ ...panel.value, ata_chapters: chapters.value })
    else if (panel.value.id !== undefined)
      await orgsStore.updatePanel(panel.value.id, { ...panel.value, ata_chapters: chapters.value })
    showModal.value = false
    emit('saved')
  } catch (error) {
    chapterInUse.value = getApiErrorCode(error) === 'PANEL_CHAPTER_IN_USE'
  } finally {
    saving.value = false
  }
}
defineExpose({ openModal })
</script>

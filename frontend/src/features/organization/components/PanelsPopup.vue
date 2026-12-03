<template>
  <n-modal
    v-model:show="showModal"
    preset="card"
    title="Panel Information"
    :on-after-leave="onAfterLeave"
    class="app-modal"
  >
    <template #header-extra>
      <n-button
        v-if="popupMode == 'view'"
        ghost
        type="warning"
        @click="setPopupMode('update')"
        size="small"
        style="margin: 10px"
      >
        <template #icon>
          <Edit24Regular />
        </template>
      </n-button>
    </template>

    <n-form ref="formRef" :model="panel" :rules="rules">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="12" path="project" label="Project">
          <n-select
            v-model:value="panel.project"
            :options="projectOptions"
            placeholder="Select Project"
            disabled
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:6" path="name" label="Name">
          <n-input
            v-model:value="panel.name"
            @keydown.enter.prevent
            :readonly="popupMode == 'view'"
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:6" path="discipline" label="Panel discipline">
          <n-input
            v-model:value="panel.discipline"
            @keydown.enter.prevent
            :readonly="popupMode == 'view'"
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" label="ATA chapters">
          <n-dynamic-input
            v-model:value="chapters"
            :on-create="() => ({ ata: '', discipline: '' })"
            :disabled="popupMode === 'view'"
            create-button-label="Add ATA chapter"
          >
            <template #default="{ value }">
              <n-flex>
                <n-input
                  v-model:value="value.ata"
                  placeholder="ATA chapter"
                  aria-label="ATA chapter"
                />
                <n-input
                  v-model:value="value.discipline"
                  placeholder="Discipline (optional)"
                  aria-label="Chapter discipline"
                />
              </n-flex>
            </template>
          </n-dynamic-input>
        </n-form-item-gi>
      </n-grid>
    </n-form>

    <template #action>
      <n-flex justify="center">
        <n-button v-if="popupMode == 'new'" type="success" @click="addDatabase">Add</n-button>
        <n-button v-else-if="popupMode == 'update'" type="warning" @click="updateDatabase"
          >Update</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import {
  IPanel,
  IProject,
  type PanelAtaChapter,
  type OrganizationOption
} from '@/features/organization/models/orgs'
import { FormRules, NModal } from 'naive-ui'
import { Edit24Regular } from '@vicons/fluent'
import { validateForm } from '@/shared/composables/forms'
import { useOrganizationController } from '@/features/organization/composables/organizationController'

const orgsStore = useOrganizationController()

const rules = ref<FormRules>({
  name: [
    {
      required: true,
      trigger: 'blur'
    }
  ]
})

const formRef = ref()
const showModal = ref(false)
const panel = ref<IPanel>({} as IPanel)
const chapters = ref<PanelAtaChapter[]>([])
const popupMode = ref()
const projectOptions = ref<OrganizationOption[]>([])

function openModal(value: IPanel, mode: string) {
  popupMode.value = mode
  const dummy = JSON.parse(JSON.stringify(value))
  panel.value = dummy
  chapters.value =
    dummy.ata_chapters ??
    (dummy.ata ? [{ ata: dummy.ata, discipline: dummy.discipline || '' }] : [])
  showModal.value = true
  projectOptions.value = orgsStore.getProjects.map((project: IProject) => {
    return { label: project.name, value: project.slug }
  })
}

function closeModal() {
  showModal.value = false
}

async function addDatabase() {
  if (!(await validateForm(formRef.value))) return
  try {
    await orgsStore.createPanel({ ...panel.value, ata_chapters: chapters.value })
    closeModal()
  } catch (err) {
    console.error(err)
  }
}

async function updateDatabase() {
  if (!(await validateForm(formRef.value))) return
  if (panel.value.id === undefined) throw new Error('Cannot update a panel without an ID.')
  try {
    await orgsStore.updatePanel(panel.value.id, { ...panel.value, ata_chapters: chapters.value })
    closeModal()
  } catch (err) {
    console.error(err)
  }
}

function setPopupMode(mode: string) {
  popupMode.value = mode
}

function onAfterLeave() {}

defineExpose({ openModal })

onMounted(() => {})
</script>

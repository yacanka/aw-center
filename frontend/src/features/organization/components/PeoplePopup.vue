<template>
  <n-modal
    v-model:show="showModal"
    preset="card"
    :title="popupMode === 'new' ? 'New person' : 'Edit person'"
    class="app-modal"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
  >
    <n-form :disabled="saving" ref="formRef" :model="person" :rules="rules">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="0:12 640:3" path="person_id" label="Person ID">
          <n-input v-model:value="person.person_id" :maxlength="32" @keydown.enter.prevent />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:4" path="name" label="Name">
          <n-input v-model:value="person.name" @keydown.enter.prevent />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 640:5" path="email" label="Email">
          <n-input v-model:value="person.email" @keydown.enter.prevent />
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
import { ref } from 'vue'
import { type FormInst, type FormRules } from 'naive-ui'
import type { IPerson } from '../models/orgs'
import { useOrganizationController } from '../composables/organizationController'
import { validateForm } from '@/shared/composables/forms'

const orgsStore = useOrganizationController()
const emit = defineEmits<{ saved: [] }>()
const saving = ref(false)
const showModal = ref(false)
const popupMode = ref<'new' | 'update'>('new')
const formRef = ref<FormInst | null>(null)
const rules = ref<FormRules>({
  name: [{ required: true, trigger: 'blur' }],
  email: [{ required: true, type: 'email', trigger: 'blur' }],
  person_id: [
    { required: true, trigger: 'blur' },
    { max: 32, message: 'Use at most 32 characters.', trigger: 'blur' }
  ]
})

const person = ref<IPerson>({} as IPerson)

function openModal(value: IPerson, mode: 'new' | 'update') {
  popupMode.value = mode
  person.value = { ...value }
  showModal.value = true
}
async function save() {
  if (saving.value) return
  saving.value = true
  try {
    if (!(await validateForm(formRef.value))) return
    if (popupMode.value === 'new') await orgsStore.createPerson(person.value)
    else if (person.value.id !== undefined)
      await orgsStore.updatePerson(person.value.id, person.value)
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

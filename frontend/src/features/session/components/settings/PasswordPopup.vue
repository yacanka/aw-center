<template>
  <n-modal
    v-model:show="popup.visible"
    preset="card"
    :title="t('Change password')"
    class="app-modal"
    transform-origin="center"
  >
    <n-form ref="formRef" :model="passwords" :rules="rules">
      <n-alert v-if="problem" type="error">
        <ErrorMessage :message="problem" />
      </n-alert>
      <n-grid :x-gap="12" :cols="12">
        <n-form-item-gi span="12" path="current_password" :label="t('Current Password')">
          <n-input
            type="password"
            v-model:value="passwords.current_password"
            :input-props="{ autocomplete: 'current-password' }"
            :placeholder="t('Enter password')"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" path="new_password" :label="t('New Password')">
          <n-input
            type="password"
            v-model:value="passwords.new_password"
            :input-props="{ autocomplete: 'new-password' }"
            :placeholder="t('Enter new password')"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
        <n-form-item-gi span="12" path="confirm_password" :label="t('Confirm Password')">
          <n-input
            type="password"
            v-model:value="passwords.confirm_password"
            :input-props="{ autocomplete: 'new-password' }"
            :placeholder="t('Enter new password again')"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
      </n-grid>
      <n-flex justify="center" style="margin-top: 8px">
        <n-button @click="onClick" :disabled="popup.buttonDisabled"> {{ t('Save') }} </n-button>
      </n-flex>
    </n-form>
  </n-modal>
</template>

<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { ref } from 'vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { validateForm } from '@/shared/composables/forms'
import { FormRules } from 'naive-ui'
import { useSessionStore } from '@/features/session/stores/session'
import { newPasswordRules } from '@/features/session/services/passwordPolicy'

interface IChangePassword {
  current_password: string
  new_password: string
  confirm_password: string
}

const popup = ref({
  visible: false,
  buttonDisabled: false
})
const t = useInterfaceText()
const session = useSessionStore()

const getFieldDefaults = () => {
  return {
    current_password: '',
    new_password: '',
    confirm_password: ''
  }
}
const passwords = ref<IChangePassword>(getFieldDefaults())
const problem = ref<ErrorFeedback>('')
const formRef = ref()

const rules: FormRules = {
  current_password: [{ required: true, trigger: 'blur' }],
  new_password: newPasswordRules,
  confirm_password: [
    { required: true, trigger: 'blur' },
    {
      validator: (_rule, value) => {
        if (value != passwords.value.new_password) {
          return new Error(errorText('Passwords must match', 'Parolalar eşleşmiyor.'))
        }
        return true
      },
      trigger: ['blur']
    }
  ]
}

async function onClick() {
  if (
    popup.value.buttonDisabled ||
    !(await validateForm(formRef.value)) ||
    popup.value.buttonDisabled
  )
    return
  problem.value = ''
  try {
    window.$loadingBar.start()
    popup.value.buttonDisabled = true
    await session.changePassword(passwords.value)
    passwords.value = getFieldDefaults()
    popup.value.visible = false
    window.$loadingBar.finish()
  } catch (err) {
    window.$loadingBar.error()
    problem.value = formatApiErrorFeedback(err)
  } finally {
    popup.value.buttonDisabled = false
  }
}

function openModal() {
  problem.value = ''
  passwords.value = getFieldDefaults()
  popup.value.visible = true
}

defineExpose({
  openModal
})
</script>

<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref } from 'vue'
import type { FormInst, FormRules } from 'naive-ui'
import { useSessionStore } from '@/features/session/stores/session'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { validateForm } from '@/shared/composables/forms'

const t = useInterfaceText()
const store = useSessionStore()
const profile = ref({
  first_name: store.getUser.first_name || '',
  last_name: store.getUser.last_name || '',
  email: store.getUser.email || ''
})
const form = ref<FormInst>()
const saving = ref(false)
const error = ref<ErrorFeedback>('')
const changed = computed(() =>
  (Object.keys(profile.value) as (keyof typeof profile.value)[]).some(
    (field) => profile.value[field] !== (store.getUser[field] || '')
  )
)
const rules = computed<FormRules>(() => ({
  first_name: {
    max: 150,
    message: errorText('Use at most 150 characters.', 'En fazla 150 karakter girin.'),
    trigger: 'blur'
  },
  last_name: {
    max: 150,
    message: errorText('Use at most 150 characters.', 'En fazla 150 karakter girin.'),
    trigger: 'blur'
  },
  email: [
    {
      required: true,
      message: errorText('Enter your email address.', 'E-posta adresinizi girin.'),
      trigger: 'blur'
    },
    {
      type: 'email',
      max: 254,
      message: errorText('Enter a valid email address.', 'Geçerli bir e-posta adresi girin.'),
      trigger: 'blur'
    }
  ]
}))

async function save() {
  if (saving.value || !changed.value) return
  if (!(await validateForm(form.value ?? null)) || saving.value) return
  saving.value = true
  error.value = ''
  try {
    profile.value = await store.updateProfile({ ...profile.value })
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-form ref="form" :model="profile" :rules="rules" :disabled="saving" @submit.prevent="save">
    <n-form-item
      :label="t('First name')"
      path="first_name"
      :label-props="{ for: 'profile-first-name' }"
    >
      <n-input
        v-model:value="profile.first_name"
        :input-props="{ id: 'profile-first-name', autocomplete: 'given-name' }"
        :maxlength="150"
      />
    </n-form-item>
    <n-form-item
      :label="t('Last name')"
      path="last_name"
      :label-props="{ for: 'profile-last-name' }"
    >
      <n-input
        v-model:value="profile.last_name"
        :input-props="{ id: 'profile-last-name', autocomplete: 'family-name' }"
        :maxlength="150"
      />
    </n-form-item>
    <n-form-item :label="t('Email address')" path="email" :label-props="{ for: 'profile-email' }">
      <n-input
        v-model:value="profile.email"
        :input-props="{ id: 'profile-email', autocomplete: 'email', inputmode: 'email' }"
        :maxlength="254"
      />
    </n-form-item>
    <p v-if="error" role="alert" class="profile-error"><ErrorMessage :message="error" /></p>
    <n-button attr-type="submit" type="primary" :loading="saving" :disabled="saving || !changed">
      {{ t('Save profile') }}
    </n-button>
  </n-form>
</template>

<style scoped>
.profile-error {
  margin: 0 0 16px;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>

<template>
  <n-flex justify="center" align="center" class="invite-page">
    <n-card title="Create your AW Center account" class="invite-card">
      <n-spin :show="loading">
        <n-alert
          v-if="errorMessage"
          type="error"
          :title="errorText('Invitation unavailable', 'Davet kullanılamıyor')"
        >
          <ErrorMessage :message="errorMessage" />
        </n-alert>
        <n-space v-else-if="context" vertical size="large">
          <n-alert type="info" :bordered="false">
            This invitation is for {{ context.email }} and expires {{ formattedExpiry }}.
          </n-alert>
          <n-alert v-if="authenticated" type="warning">
            Sign out or open this link in a private browser window before registering.
          </n-alert>
          <n-form ref="form" :model="account" :rules="rules" label-placement="top">
            <n-grid cols="1 640:2" responsive="screen" x-gap="12">
              <n-form-item-gi label="Email">
                <n-input :value="context.email" disabled />
              </n-form-item-gi>
              <n-form-item-gi label="Username" path="username">
                <n-input
                  v-model:value="account.username"
                  :input-props="{ autocomplete: 'username' }"
                  maxlength="6"
                  placeholder="U12345"
                />
                <n-text depth="3">One letter followed by five digits.</n-text>
              </n-form-item-gi>
              <n-form-item-gi label="First name" path="first_name">
                <n-input
                  v-model:value="account.first_name"
                  :input-props="{ autocomplete: 'given-name' }"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Last name" path="last_name">
                <n-input
                  v-model:value="account.last_name"
                  :input-props="{ autocomplete: 'family-name' }"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Password" path="password">
                <n-input
                  v-model:value="account.password"
                  type="password"
                  show-password-on="mousedown"
                  :input-props="{ autocomplete: 'new-password' }"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Confirm password" path="password_confirm">
                <n-input
                  v-model:value="account.password_confirm"
                  type="password"
                  show-password-on="mousedown"
                  :input-props="{ autocomplete: 'new-password' }"
                />
              </n-form-item-gi>
            </n-grid>
          </n-form>
          <n-button
            type="primary"
            block
            :loading="submitting"
            :disabled="authenticated"
            @click="register"
          >
            Create account
          </n-button>
        </n-space>
        <n-button v-if="errorMessage" block style="margin-top: 16px" @click="goToLogin">
          {{ errorText('Go to sign in', 'Giriş yap') }}
        </n-button>
      </n-spin>
    </n-card>
  </n-flex>
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { FormInst, FormRules } from 'naive-ui'
import { validateForm } from '@/shared/composables/forms'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  acceptUserInvitation,
  inspectUserInvitation,
  type InvitationAccount,
  type InvitationContext
} from '@/features/session/api/userInvitations'
import { useSessionStore } from '@/features/session/stores/session'
import { newPasswordRules } from '@/features/session/services/passwordPolicy'
import { USERNAME_MESSAGE, USERNAME_PATTERN } from '@/features/session/services/usernamePolicy'

const route = useRoute()
const router = useRouter()
const form = ref<FormInst | null>(null)
const loading = ref(true)
const submitting = ref(false)
const errorMessage = ref<ErrorFeedback>('')
const context = ref<InvitationContext | null>(null)
const token = ref('')
const session = useSessionStore()
const authenticated = computed(() => session.isAuthenticated)
const account = ref<Omit<InvitationAccount, 'token'>>({
  username: '',
  first_name: '',
  last_name: '',
  password: '',
  password_confirm: ''
})
const rules: FormRules = {
  username: [
    {
      required: true,
      pattern: USERNAME_PATTERN,
      message: USERNAME_MESSAGE,
      trigger: ['input', 'blur']
    }
  ],
  first_name: [{ required: true, message: 'First name is required.' }],
  last_name: [{ required: true, message: 'Last name is required.' }],
  password: newPasswordRules,
  password_confirm: [
    { required: true, message: 'Confirm your password.' },
    {
      validator: (_rule, value) => value === account.value.password,
      message: 'Passwords do not match.',
      trigger: ['blur', 'input']
    }
  ]
}
const formattedExpiry = computed(() => {
  if (!context.value) return ''
  return formatTurkishDateTime(context.value.expires_at)
})

onMounted(async () => {
  await session.bootstrap()
  await loadInvitation()
})

async function loadInvitation(): Promise<void> {
  token.value = route.hash.startsWith('#') ? route.hash.slice(1) : ''
  if (!token.value) {
    errorMessage.value = errorText(
      'The invitation link is incomplete. Open the newest invitation from your administrator.',
      'Davet bağlantısı eksik. Yöneticinizden gelen son bağlantıyı açın.'
    )
    loading.value = false
    return
  }
  try {
    context.value = await inspectUserInvitation(token.value)
  } catch (error) {
    errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    loading.value = false
  }
}

async function register(): Promise<void> {
  if (!(await validateForm(form.value)) || submitting.value) return
  submitting.value = true
  try {
    await acceptUserInvitation({ token: token.value, ...account.value })
    window.history.replaceState(null, '', '/app/login')
    window.$message.success('Account created. Sign in with your new credentials.')
    await router.replace({ name: 'login' })
  } catch (error) {
    showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    submitting.value = false
  }
}

async function goToLogin(): Promise<void> {
  await router.replace({ name: 'login' })
}
</script>

<style scoped>
.invite-page {
  min-height: 100dvh;
  padding: var(--app-gutter);
}
.invite-card {
  max-width: 720px;
  width: 100%;
}
</style>

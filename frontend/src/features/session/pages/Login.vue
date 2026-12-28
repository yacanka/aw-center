<script setup lang="ts">
import { computed, ref } from 'vue'
import ParticleTextAnimator from '@/shared/components/ParticleTextAnimator.vue'
import { NFormItem, useThemeVars, type FormInst, type FormRules } from 'naive-ui'
import { useRouter, useRoute } from 'vue-router'
import { validateForm } from '@/shared/composables/forms'
import { errorText } from '@/shared/api/errorLanguage'
import { useSessionStore } from '@/features/session/stores/session'
import { applyPreferredTheme } from '@/app/services/theme'
import LoginTagline from '@/features/session/components/LoginTagline.vue'
import PasswordRecovery from '@/features/session/components/user/PasswordRecovery.vue'
import { safePostLoginPath } from '@/features/session/services/accessPolicy'
import { authenticatedHomeRoute } from '@/features/session/services/sessionRouteGuard'
import { takePasswordResetCapability } from '@/features/session/services/passwordResetCapability'
import { USERNAME_MESSAGE, USERNAME_PATTERN } from '@/features/session/services/usernamePolicy'

const themeVars = useThemeVars()
const particleColors = computed(() => [themeVars.value.textColor1])

const route = useRoute()
const router = useRouter()

interface Credentials {
  username: string
  password: string
}

const loginCredentials = ref<Credentials>({ username: '', password: '' })

const resetCapability = ref(takePasswordResetCapability())
const userId = computed(() => resetCapability.value?.uid ?? '')
const userToken = computed(() => resetCapability.value?.token ?? '')
const loginForm = ref<FormInst | null>(null)
const passwordRecovery = ref<InstanceType<typeof PasswordRecovery> | null>(null)

const userStore = useSessionStore()

const rules: FormRules = {
  username: [
    {
      required: true,
      message: errorText('Username required', 'Kullanıcı adınızı girin.'),
      trigger: 'blur'
    },
    {
      pattern: USERNAME_PATTERN,
      message: errorText(USERNAME_MESSAGE, 'Bir harf ve ardından beş rakam girin. Örneğin U12345.'),
      trigger: ['input', 'blur']
    }
  ],
  password: [
    {
      required: true,
      message: errorText('Password required', 'Parolanızı girin.'),
      trigger: 'blur'
    }
  ]
}

async function handleLogin() {
  if (userStore.loading || !(await validateForm(loginForm.value))) return
  const authenticatedUser = await userStore.login(loginCredentials.value)
  loginCredentials.value.password = ''
  if (!authenticatedUser) return

  applyPreferredTheme(userStore.getPreferences)
  await router.replace(
    authenticatedUser.dashboard_only === true
      ? authenticatedHomeRoute(authenticatedUser)
      : safePostLoginPath(route.query.redirect)
  )
}

async function retrySessionBootstrap(): Promise<void> {
  const status = await userStore.bootstrap(true)
  if (status === 'authenticated') await router.replace(authenticatedHomeRoute(userStore.getUser))
}

function openPasswordRecovery(): void {
  passwordRecovery.value?.openRequestModal()
}
</script>

<template>
  <main class="login-page">
    <header class="login-brand">AW Center<span class="brand-dot" aria-hidden="true"></span></header>
    <div class="login-layout">
      <section class="login-intro" aria-labelledby="brand-heading">
        <div class="intro-rule" aria-hidden="true"></div>
        <h1 id="brand-heading">
          <ParticleTextAnimator text="AW Center" :colors="particleColors" />
        </h1>
        <LoginTagline />
      </section>
      <section class="login-panel" aria-label="Account access">
        <div v-if="userStore.status === 'unavailable'" class="session-notice" role="alert">
          <strong>{{
            errorText('Session service unavailable', 'Oturum hizmetine ulaşılamadı.')
          }}</strong>
          <p>
            {{
              errorText(
                'AW Center could not verify your session. Check your connection and try again.',
                'Oturum doğrulanamadı. Bağlantınızı kontrol edip tekrar deneyin.'
              )
            }}
          </p>
          <n-button :loading="userStore.loading" @click="retrySessionBootstrap">{{
            errorText('Try again', 'Tekrar dene')
          }}</n-button>
        </div>
        <template v-if="!userToken || !userId">
          <header class="form-heading">
            <h2>Welcome back</h2>
            <p>Login to your AW Center account.</p>
          </header>
          <n-form
            ref="loginForm"
            :model="loginCredentials"
            size="large"
            :rules="rules"
            label-placement="top"
            @submit.prevent="handleLogin"
          >
            <n-form-item label="Username" path="username">
              <n-input
                v-model:value="loginCredentials.username"
                type="text"
                maxlength="6"
                placeholder="Enter your registration number (e.g. U12345)"
                :input-props="{
                  autocomplete: 'username',
                  spellcheck: false,
                  'aria-label': 'Username'
                }"
              />
            </n-form-item>
            <n-form-item label="Password" path="password">
              <n-input
                v-model:value="loginCredentials.password"
                type="password"
                placeholder="Enter your password"
                show-password-on="mousedown"
                :input-props="{ autocomplete: 'current-password', 'aria-label': 'Password' }"
              />
            </n-form-item>
            <div class="recovery-link">
              <n-button text type="primary" @click="openPasswordRecovery"
                >Forgot Password?</n-button
              >
            </div>
            <n-button
              block
              type="primary"
              size="large"
              attr-type="submit"
              :loading="userStore.loading"
            >
              Login
            </n-button>
          </n-form>
        </template>
        <PasswordRecovery
          ref="passwordRecovery"
          :user-id="userId"
          :user-token="userToken"
          @completed="resetCapability = null"
        />
      </section>
    </div>
    <footer class="login-footer">AW Center</footer>
  </main>
</template>

<style scoped>
.login-page {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  padding: 36px clamp(24px, 6vw, 96px) 24px;
  background: v-bind('themeVars.bodyColor');
  color: v-bind('themeVars.textColor2');
  font-family: v-bind('themeVars.fontFamily');
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.7px;
}

.brand-dot {
  width: 6px;
  height: 6px;
  background: v-bind('themeVars.primaryColor');
}

.login-layout {
  display: grid;
  grid-template-columns: 1fr 1fr;
  align-items: center;
  flex: 1;
  width: min(100%, 1080px);
  margin: 64px auto;
}

.login-intro {
  padding-right: 48px;
}

.intro-rule {
  width: 48px;
  height: 3px;
  margin-bottom: 32px;
  background: v-bind('themeVars.primaryColor');
}

.login-intro h1 {
  margin: 0;
  font-size: clamp(64px, 7.5vw, 108px);
  font-weight: 600;
  line-height: 0.98;
  letter-spacing: -0.065em;
}

.login-panel {
  min-width: 0;
  padding: 48px;
  background: v-bind('themeVars.cardColor');
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: v-bind('themeVars.borderRadius');
}

.form-heading {
  margin-bottom: 32px;
}

.form-heading h2 {
  margin: 0 0 8px;
  font-size: 28px;
  font-weight: 600;
  letter-spacing: -1px;
  line-height: 1.25;
}

.form-heading p {
  margin: 0;
  color: v-bind('themeVars.textColor3');
  font-size: 14px;
}

.recovery-link {
  display: flex;
  justify-content: flex-end;
  margin: -4px 0 28px;
}

.session-notice {
  margin-bottom: 28px;
  padding: 16px;
  border-left: 3px solid v-bind('themeVars.primaryColor');
  background: v-bind('themeVars.bodyColor');
  font-size: 14px;
}

.session-notice p {
  margin: 8px 0 16px;
}

.login-footer {
  border-top: 1px solid v-bind('themeVars.borderColor');
  padding-top: 18px;
  color: v-bind('themeVars.textColor3');
  font-size: 12px;
}

@media (max-width: 760px) {
  .login-page {
    padding: 24px;
  }

  .login-layout {
    grid-template-columns: 1fr;
    gap: 36px;
    max-width: 440px;
    margin-block: 48px;
  }

  .login-intro {
    padding: 0;
  }

  .intro-rule {
    margin-bottom: 20px;
  }

  .login-intro h1 {
    font-size: clamp(48px, 12vw, 56px);
  }

  .login-panel {
    padding: 28px 16px;
  }
}
</style>

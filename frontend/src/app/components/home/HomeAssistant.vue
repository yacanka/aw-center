<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import { useThemeVars } from 'naive-ui'
import { ArrowUp24Regular, Edit24Regular } from '@vicons/fluent'
import type { CommandSource } from '@/app/services/commandSearch'
import AssistantMessage from '@/features/assistant/components/AssistantMessage.vue'
import { useAssistantConversation } from '@/features/assistant/composables/useAssistantConversation'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import HomeSuggestions from './HomeSuggestions.vue'

defineProps<{ options: CommandSource[] }>()
const theme = useThemeVars()
const t = useInterfaceText()
const promptConnection = useConnectionPrompt()
const {
  store,
  input,
  draft,
  newReply,
  configured,
  characterCount,
  tooLong,
  canSend,
  trackScroll,
  scrollToLatest,
  newConversation,
  submit,
  onKeydown
} = useAssistantConversation()
const chatting = computed(() => store.messages.length > 0)
const compact = useMediaQuery('(max-width: 540px)')
const placeholder = computed(() => {
  if (compact.value) return t('Search or ask…')
  return chatting.value ? t('Ask a follow-up') : t('Find a tool or ask the assistant')
})
const manuallyCleared = ref(false)
const showSuggestions = computed(
  () => !chatting.value || Boolean(draft.value.trim()) || manuallyCleared.value
)

onMounted(() => {
  void store.loadCatalog(store.catalog?.status === 'disconnected')
  scrollToLatest()
})

function editDraft(value: string) {
  manuallyCleared.value = !value.trim()
  draft.value = value
}

async function chooseExample(question: string) {
  editDraft(question)
  await nextTick()
  input.value?.focus()
}
</script>

<template>
  <section class="home-assistant" :class="{ chatting }" tabindex="-1" aria-label="AW Center">
    <div class="home-actions">
      <n-button v-if="chatting" round quaternary @click="newConversation">
        <template #icon><n-icon :component="Edit24Regular" /></template>
        {{ t('New chat') }}
      </n-button>
      <slot />
    </div>

    <div v-if="!chatting" class="welcome">
      <img :src="'/app/icons/pwa-512.png'" alt="AW Center" width="146" height="146" />
      <h1>{{ t('What would you like to do today?') }}</h1>
    </div>
    <div
      v-else
      ref="conversation"
      class="conversation"
      role="log"
      :aria-label="t('Assistant conversation')"
      aria-live="polite"
      aria-relevant="additions text"
      :aria-busy="store.pending"
      @scroll="trackScroll"
    >
      <AssistantMessage
        v-for="(message, index) in store.messages"
        :key="index"
        :message="message"
      />
      <span v-if="store.pending" role="status">{{ t('Assistant is thinking…') }}</span>
    </div>
    <n-button v-if="newReply" round @click="scrollToLatest">{{ t('New reply') }}</n-button>

    <div class="prompt-area">
      <n-alert v-if="store.error" type="warning" :bordered="false" role="alert">
        <ErrorMessage :message="store.error" />
        <n-button v-if="store.canRetry && configured" @click="store.retry">{{
          errorText('Resend last message', 'Son mesajı tekrar gönder')
        }}</n-button>
      </n-alert>
      <form class="prompt" @submit.prevent="submit">
        <n-input
          ref="input"
          type="textarea"
          size="large"
          :value="draft"
          :bordered="false"
          :resizable="false"
          :autosize="{ minRows: 1, maxRows: 5 }"
          :placeholder="placeholder"
          :input-props="{
            'aria-label': t('Find a tool or ask the assistant'),
            'aria-describedby': 'home-assistant-info',
            'aria-invalid': tooLong,
            autocomplete: 'off',
            spellcheck: false
          }"
          @update:value="editDraft"
          @keydown="onKeydown"
        />
        <n-button
          circle
          type="primary"
          size="large"
          attr-type="submit"
          :aria-label="t('Send to assistant')"
          :title="t('Send to assistant')"
          :disabled="!canSend"
          :loading="store.pending"
        >
          <template #icon><n-icon :component="ArrowUp24Regular" /></template>
        </n-button>
      </form>
      <HomeSuggestions
        v-if="showSuggestions"
        :options="options"
        :draft="draft"
        @choose="chooseExample"
      />
      <div id="home-assistant-info" role="status">
        <n-text v-if="tooLong" type="error"
          >{{ characterCount }} · {{ t('Maximum 4,000 characters') }}</n-text
        >
        <span v-else-if="store.catalogPending">{{ t('Checking chat availability…') }}</span>
        <span v-else-if="configured">{{
          t(
            'Suggestions are local. Sent messages go to the AI service. Avoid sensitive information.'
          )
        }}</span>
        <n-button
          v-else-if="store.catalog?.status === 'disconnected'"
          text
          type="primary"
          @click="promptConnection('ai-chat')"
          >{{
            store.canRetry
              ? errorText('Reconnect AI Chat', 'AI bağlantısını yenile')
              : t('Connect AI Chat')
          }}</n-button
        >
        <template v-else>
          {{ t('Chat is unavailable. You can still search for tools.') }}
          <n-button
            v-if="store.catalogError"
            text
            type="primary"
            @click="store.loadCatalog(true)"
            >{{ t('Retry') }}</n-button
          >
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped>
.home-assistant {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: v-bind('theme.textColor1');
  min-height: calc(100% + var(--app-gutter));
}
.home-actions {
  width: 100%;
  display: flex;
  justify-content: flex-end;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.welcome {
  text-align: center;
  margin-top: clamp(12px, 12dvh, 170px);
}
.welcome img {
  display: block;
  margin: 0 auto;
  width: clamp(100px, 17dvh, 160px);
  height: auto;
}
h1 {
  font-size: clamp(22px, 3vw, 34px);
  font-weight: 600;
  letter-spacing: -0.025em;
  line-height: 1.25;
  margin: 16px 0 26px;
}
.prompt-area,
.conversation {
  width: min(100%, 740px);
  min-width: 0;
}
.prompt-area {
  padding: 4px 4px 14px;
}
.prompt {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 66px;
  background: v-bind('theme.cardColor');
  border: 1px solid v-bind('theme.borderColor');
  border-radius: 33px;
  box-shadow: 0 3px 16px color-mix(in srgb, v-bind('theme.textColor1') 8%, transparent);
  padding: 10px 11px 10px 14px;
}
.prompt:focus-within {
  border-color: v-bind('theme.primaryColor');
}
.prompt .n-input {
  background: transparent;
  min-width: 0;
  font-size: 16px;
}
.prompt :deep(.n-input__placeholder) {
  color: v-bind('theme.textColor2');
}
.prompt .n-button {
  width: 44px;
  height: 44px;
  flex-shrink: 0;
}
.prompt-area > .n-alert {
  margin-bottom: 12px;
  overflow-wrap: anywhere;
}
#home-assistant-info {
  margin-top: 18px;
  text-align: center;
  color: v-bind('theme.textColor2');
  font-size: 12px;
}
.chatting {
  height: 100%;
}
.conversation {
  flex: 1;
  min-height: 110px;
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 12px 8px 24px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.conversation .assistant-message {
  background: transparent;
  border: none;
  padding: 0;
}
.conversation .user-message {
  background: v-bind('theme.actionColor');
  align-self: flex-end;
  border-radius: 20px;
  padding: 12px 18px;
  max-width: 85%;
}
.conversation .user-message :deep(.message-role) {
  display: none;
}
.conversation .user-message :deep(.message-content) {
  margin: 0;
}
@media (max-width: 600px), (max-height: 650px) {
  .welcome {
    margin-top: 4dvh;
  }
  .welcome img {
    width: 96px;
  }
  h1 {
    margin: 8px 0 18px;
  }
  .prompt {
    padding: 6px;
    min-height: 58px;
    gap: 0;
  }
  .home-actions :deep(.n-button) {
    min-height: 44px;
    padding: 0 8px;
  }
}
</style>

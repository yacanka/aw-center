<template>
  <article
    class="assistant-message"
    :class="{ 'user-message': message.role === 'user' }"
    :aria-label="
      catalog
        ? 'Available applications'
        : message.role === 'user'
          ? 'Your message'
          : 'Assistant response'
    "
  >
    <strong class="message-role">{{
      catalog ? 'Available applications' : message.role === 'user' ? t('You') : t('Assistant')
    }}</strong>
    <template v-if="!catalog">
      <div v-if="message.role === 'assistant'" class="message-content markdown" v-html="answer" />
      <p v-else class="message-content">{{ message.content }}</p>
    </template>
    <div v-if="applications.length" class="message-links" aria-label="Suggested applications">
      <n-button
        v-for="application in applications"
        :key="application.id"
        class="guide-button"
        block
        :aria-label="`Open ${application.title}`"
        @click="navigate(application.path)"
      >
        <span class="guide-copy"
          ><strong>{{ application.title }}</strong
          ><span>{{ application.description }}</span></span
        >
      </n-button>
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { AssistantMessage } from '@/features/assistant/stores/assistant'
import { renderAssistantMarkdown } from '@/features/assistant/models/markdown'
import { resolveAssistantPath } from '@/features/assistant/models/navigation'

const props = defineProps<{ message: AssistantMessage; catalog?: boolean }>()
const router = useRouter()
const t = useInterfaceText()
const themeVars = useThemeVars()
const answer = computed(() => renderAssistantMarkdown(props.message.content))
const applications = computed(() =>
  (props.message.applications || []).filter((item) => resolveAssistantPath(item.path, router))
)
function navigate(path: string): void {
  const target = resolveAssistantPath(path, router)
  if (target) void router.push(target)
}
</script>

<style scoped>
.assistant-message {
  background: v-bind('themeVars.cardColor');
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: v-bind('themeVars.borderRadius');
  color: v-bind('themeVars.textColor1');
  padding: 12px;
  min-width: 0;
}
.user-message {
  background: v-bind('themeVars.actionColor');
}
.message-role {
  color: v-bind('themeVars.textColor2');
}
.message-content {
  margin: 8px 0 0;
  overflow-wrap: anywhere;
  line-height: 1.6;
}
.user-message .message-content {
  white-space: pre-wrap;
}
.markdown :deep(:is(h1, h2, h3, h4, h5, h6)) {
  font-size: 1.1em;
}
.markdown :deep(:is(p, ul, ol, h1, h2, h3, h4, h5, h6, pre, blockquote)) {
  margin: 0.5em 0;
}
.markdown :deep(:is(ul, ol)) {
  padding-inline-start: 1.5em;
}
.markdown :deep(blockquote) {
  border-inline-start: 3px solid v-bind('themeVars.borderColor');
  padding-inline-start: 0.75em;
}
.markdown :deep(:is(pre, code)) {
  background: v-bind('themeVars.actionColor');
  border-radius: v-bind('themeVars.borderRadius');
  font-family: v-bind('themeVars.fontFamilyMono');
}
.markdown :deep(pre) {
  overflow-x: auto;
  padding: 0.75em;
}
.markdown :deep(pre code) {
  background: inherit;
}
.markdown :deep(table) {
  display: block;
  overflow-x: auto;
  border-collapse: collapse;
}
.markdown :deep(:is(th, td)) {
  border: 1px solid v-bind('themeVars.borderColor');
  padding: 0.25em 0.5em;
}
.message-links {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}
.guide-button {
  min-height: 44px;
  height: auto;
  padding: 10px 12px;
  text-align: left;
}
.guide-button :deep(.n-button__content) {
  white-space: normal;
  width: 100%;
  overflow-wrap: anywhere;
}
.guide-copy {
  display: grid;
  gap: 4px;
}
.guide-copy > span {
  color: v-bind('themeVars.textColor2');
}
.guide-button:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}
</style>

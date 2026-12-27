<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import { useRouter } from 'vue-router'
import {
  Apps24Regular,
  ArrowUpRight24Regular,
  ClipboardTask24Regular,
  DocumentCopy24Regular,
  DocumentPdf24Regular,
  Image24Regular
} from '@vicons/fluent'
import {
  buildNavigationCommands,
  suggestApplications,
  type CommandSource
} from '@/app/services/commandSearch'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useSessionStore } from '@/features/session/stores/session'

const props = defineProps<{ options: CommandSource[]; draft: string }>()
const emit = defineEmits<{ choose: [question: string] }>()
const theme = useThemeVars()
const router = useRouter()
const session = useSessionStore()
const t = useInterfaceText()
const labels = computed<Record<string, string>>(() => ({
  '/compare': t('Compare files'),
  '/pdf/split': t('Split PDF'),
  '/media-converter': t('Media Converter'),
  '/jobs': t('Job Center'),
  '/integrations': t('My Connections'),
  '/compdocs/coverpagecreator': t('Cover Page Creator')
}))

// The menu is already access-filtered. Settings lives under the account button.
const commands = computed(() =>
  buildNavigationCommands([...props.options, { label: t('Settings'), key: '/settings' }])
)
const results = computed(() => suggestApplications(commands.value, props.draft))
const examples = computed(() =>
  [
    { path: '/compare', icon: DocumentCopy24Regular, question: t('How do I compare files?') },
    { path: '/pdf/split', icon: DocumentPdf24Regular, question: t('How do I split a PDF?') },
    session.hasEffectiveRole('integrations', 'use_jira_subtasks')
      ? {
          path: '/jira?jira_tab=subtask',
          icon: ClipboardTask24Regular,
          question: t('How do I add a Jira subtask?')
        }
      : {
          path: '/media-converter',
          icon: Image24Regular,
          question: t('How do I convert an image?')
        }
  ].filter((example) => commands.value.some((tool) => tool.path === example.path))
)
</script>

<template>
  <div class="suggestions" aria-live="polite">
    <div v-if="!draft.trim()" class="examples" role="group" :aria-label="t('Example prompts')">
      <n-button
        v-for="example in examples"
        :key="example.path"
        round
        @click="emit('choose', example.question)"
      >
        <template #icon><n-icon :component="example.icon" /></template>
        {{ example.question }}
      </n-button>
    </div>
    <div
      v-else-if="results.length"
      class="results"
      role="group"
      :aria-label="t('Suggested applications')"
    >
      <n-button v-for="tool in results" :key="tool.path" round @click="router.push(tool.path)">
        <template #icon><n-icon :component="Apps24Regular" /></template>
        {{ labels[tool.path] ?? [tool.category, tool.label].filter(Boolean).join(' › ') }}
        <n-icon class="open-tool" :component="ArrowUpRight24Regular" />
      </n-button>
    </div>
    <span v-else>{{ t('No matching applications.') }}</span>
  </div>
</template>

<style scoped>
.suggestions {
  container-type: inline-size;
  color: v-bind('theme.textColor2');
  text-align: center;
  margin-top: 18px;
}
.examples,
.results {
  display: flex;
  gap: 10px;
  justify-content: center;
}
.n-button {
  height: auto;
  min-height: 44px;
  min-width: 0;
  max-width: 100%;
  padding: 8px 16px;
}
.n-button :deep(.n-button__content) {
  white-space: normal;
  line-height: 1.4;
  text-align: start;
}
.examples :deep(.n-button__icon),
.results .open-tool {
  color: v-bind('theme.primaryColor');
}
.open-tool {
  margin-inline-start: 8px;
  flex-shrink: 0;
}
@container (max-width: 600px) {
  .examples,
  .results {
    flex-wrap: wrap;
    gap: 6px;
  }
  .n-button {
    font-size: 13px;
    padding: 7px 12px;
  }
}
</style>

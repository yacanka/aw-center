<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { QuestionCircle20Regular } from '@vicons/fluent'

interface HelpSection {
  title: string
  description: string
}

interface TabHelp {
  title: string
  purpose: string
  sections: HelpSection[]
}

const HELP_BY_TAB: Record<string, TabHelp> = {
  overview: {
    title: 'Overview',
    purpose: 'Review the document summary and use its common actions.',
    sections: [
      section('Quick actions', 'Open, edit, export, or copy the AW Center link to this document.'),
      section('Document identity', 'Review Panel, ATA, references, responsible, and signatures.'),
      section('Requirements', 'See the requirements linked to this document.'),
      section('Notes', 'Read supporting context stored with the document.')
    ]
  },
  tracking: {
    title: 'Tracking & Alerts',
    purpose: 'Follow this document to receive personal alerts in the Action Center.',
    sections: [
      section(
        'Revision checks',
        'AW Center checks the document and cover using the revision sources available in this project.'
      ),
      section(
        'Late delivery',
        'After the target date, you get a reminder to email the relevant people if delivery is still pending. AW Center sends no email.'
      )
    ]
  },
  transition: {
    title: 'Transition',
    purpose: 'Record an audited lifecycle status change.',
    sections: [
      section('New status', 'Select the lifecycle state that becomes effective.'),
      section('Date and reason', 'Record the effective date with optional context.')
    ]
  },
  activity: {
    title: 'Activity',
    purpose: 'Inspect the chronological audit trail.',
    sections: [section('Timeline', 'See document revisions and workflow transitions.')]
  }
}

const props = defineProps<{ tab: string; active: boolean; checks?: boolean }>()
const show = ref(false)
const help = computed(() => {
  const tab = HELP_BY_TAB[props.tab] || HELP_BY_TAB.overview
  if (props.tab !== 'tracking' || props.checks) return tab
  return { ...tab, sections: tab.sections.filter((item) => item.title !== 'Revision checks') }
})

watch(
  () => props.active,
  (active) => {
    if (!active) show.value = false
  },
  { flush: 'sync' }
)

function section(title: string, description: string): HelpSection {
  return { title, description }
}
</script>

<template>
  <n-popover
    :show="show"
    trigger="click"
    placement="bottom-end"
    :width="320"
    @update:show="show = $event"
  >
    <template #trigger>
      <n-button quaternary circle size="small" aria-label="Help for current workspace tab">
        <template #icon><QuestionCircle20Regular /></template>
      </n-button>
    </template>
    <n-space vertical :size="10" class="context-help">
      <div>
        <n-text strong>{{ help.title }}</n-text>
        <n-text tag="p" depth="3">{{ help.purpose }}</n-text>
      </div>
      <div v-for="item in help.sections" :key="item.title" class="context-help-section">
        <n-text strong>{{ item.title }}</n-text>
        <n-text tag="p" depth="3">{{ item.description }}</n-text>
      </div>
    </n-space>
  </n-popover>
</template>

<style scoped>
.context-help p {
  margin: 2px 0 0;
}

.context-help-section {
  padding-top: 8px;
  border-top: 1px solid var(--n-border-color);
}
</style>

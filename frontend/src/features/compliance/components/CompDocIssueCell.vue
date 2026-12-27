<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { useThemeVars } from 'naive-ui'
import { ArrowClockwise16Regular, ChevronDown16Regular, Dismiss16Regular } from '@vicons/fluent'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { accessibleTagColors } from '../api/compdocStatusColors'
import type { IssueValues } from '../composables/issueChecks'
import type { IssueProvider, IssueResult } from '../api/issueLookup'

const props = defineProps<{
  number: string
  expected: string
  results?: IssueValues
  connecting: boolean
}>()
const emit = defineEmits<{
  check: []
  connect: [provider: IssueProvider]
  dblclick: [event: MouseEvent]
}>()
const t = useInterfaceText()
const theme = useThemeVars()
const open = ref(false)
const trigger = ref<HTMLButtonElement>()
const details = ref<HTMLElement>()
const inWorkColors = computed(() =>
  accessibleTagColors(theme.value.infoColor, theme.value.popoverColor)
)
const sources = [
  { key: 'docproof', name: 'DocProof', short: 'DP' },
  { key: 'teamcenter', name: 'Teamcenter', short: 'TC' }
] as const
const rows = computed(() =>
  sources.flatMap((source) => {
    const result = props.results?.[source.key]
    if (result === undefined) return []
    const status = describe(source.key, result)
    const color = status.type === 'default' ? undefined : theme.value[`${status.type}Color`]
    return [
      {
        ...source,
        result,
        ...status,
        colors: (color && accessibleTagColors(color, theme.value.cardColor)) || undefined
      }
    ]
  })
)
const busy = computed(() => rows.value.some((row) => row.result === null))

function describe(
  provider: IssueProvider,
  result: IssueResult | null
): { type: 'default' | 'success' | 'warning' | 'error'; icon: string; label: string } {
  if (!result) return { type: 'default', icon: '…', label: t('Checking') }
  if (result.error) return { type: 'error', icon: '!', label: t(result.error) }
  if (!result.issue) return { type: 'default', icon: '—', label: t('No released issue') }
  const same = result.issue === props.expected
  return {
    type: same ? 'success' : 'warning',
    icon: same ? '✓' : '≠',
    label: provider === 'teamcenter' ? 'Released' : t(same ? 'Matches' : 'Different')
  }
}

function show(event: MouseEvent) {
  // A click can land on a partially visible cell in the horizontal scroller.
  if (event.currentTarget instanceof HTMLElement) {
    event.currentTarget.scrollIntoView({
      block: 'nearest',
      inline: window.innerWidth < 680 ? 'center' : 'nearest',
      behavior: 'instant'
    })
  }
  open.value = true
  if (!props.results) emit('check')
  void nextTick(() => details.value?.focus({ preventScroll: true }))
}
function close() {
  open.value = false
  trigger.value?.focus({ preventScroll: true })
}
</script>
<template>
  <n-popover
    trigger="manual"
    :show="open"
    placement="bottom"
    :on-clickoutside="
      () => {
        if (!connecting) open = false
      }
    "
    width="min(340px, calc(50vw + 32px))"
    @update:show="open = $event"
  >
    <template #trigger>
      <button
        ref="trigger"
        type="button"
        class="issue-trigger"
        :title="t('Revision check')"
        :aria-expanded="open"
        :aria-label="
          t('Revision check') +
          ' · ' +
          number +
          ' · ' +
          t('Recorded issue') +
          ' ' +
          (expected || '—')
        "
        aria-haspopup="dialog"
        @click.stop="show"
        @dblclick.stop="emit('dblclick', $event)"
        @keydown.esc.stop="close"
      >
        <strong>{{ expected || '—' }}</strong>
        <n-tag
          v-for="row in rows"
          :key="row.key"
          size="tiny"
          :bordered="false"
          :type="row.type"
          :color="row.colors"
          :title="row.name + ' · ' + row.label"
        >
          {{ row.icon }} {{ row.short }} {{ row.result?.issue }}
        </n-tag>
        <n-icon :size="12" :component="ChevronDown16Regular" />
      </button>
    </template>
    <section
      ref="details"
      tabindex="-1"
      class="issue-details"
      role="dialog"
      :aria-label="t('Revision check')"
      @keydown.esc.stop="close"
    >
      <div class="issue-line issue-header">
        <strong>{{ t('Revision check') }}</strong>
        <n-button quaternary circle size="small" :aria-label="t('Close')" @click="close"
          ><template #icon><Dismiss16Regular /></template
        ></n-button>
      </div>
      <n-text depth="3">{{ number }} · {{ t('Recorded issue') }} {{ expected || '—' }}</n-text>
      <div
        v-for="row in rows"
        :key="row.key"
        class="issue-provider"
        :style="{ borderColor: theme.dividerColor }"
      >
        <div class="issue-line issue-header">
          <strong>{{ row.name }}</strong>
          <strong>{{ row.result?.issue }}</strong>
          <n-tag :type="row.type" :color="row.colors" size="small" :bordered="false"
            >{{ row.icon }} {{ row.label }}</n-tag
          >
        </div>
        <n-text v-if="row.key === 'teamcenter' && row.result?.issue" class="issue-time">
          {{ t('Release date') }}
          {{ row.result.releasedAt ? formatTurkishDateTime(row.result.releasedAt) : '—' }}
        </n-text>
        <div v-for="issue in row.result?.inWork" :key="issue" class="issue-line">
          <strong>{{ issue }}</strong>
          <n-tag type="info" :color="inWorkColors" size="small" :bordered="false">In Work</n-tag>
        </div>
        <n-button
          v-if="row.result?.error === 'Connection required'"
          :disabled="connecting"
          size="small"
          @click="emit('connect', row.key)"
        >
          {{ t('Connect') }} · {{ row.name }}
        </n-button>
        <n-text v-if="row.result" depth="3" class="issue-time"
          >{{ t('Last checked') }} {{ formatTurkishDateTime(row.result.checkedAt) }}</n-text
        >
      </div>
      <div class="issue-line">
        <n-button size="small" :loading="busy" :disabled="connecting" @click="emit('check')"
          ><template #icon><ArrowClockwise16Regular /></template>{{ t('Refresh') }}</n-button
        >
      </div>
    </section>
  </n-popover>
</template>
<style scoped>
.issue-trigger,
.issue-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.issue-trigger {
  width: 100%;
  flex-wrap: nowrap;
  gap: 3px;
  min-height: 28px;
  justify-content: center;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  padding: 0;
  cursor: pointer;
  white-space: nowrap;
}
.issue-trigger strong {
  overflow: hidden;
  text-overflow: ellipsis;
}
.issue-trigger:hover {
  color: var(--compdoc-focus);
}
.issue-trigger:focus-visible {
  outline: 2px solid var(--compdoc-focus);
  outline-offset: 2px;
}
.issue-trigger :deep(.n-tag) {
  min-width: 0;
  max-width: 100%;
  padding: 0 3px;
  cursor: pointer;
}
.issue-trigger :deep(.n-tag__content) {
  overflow: hidden;
  text-overflow: ellipsis;
  display: block;
}
.issue-details {
  overflow-wrap: anywhere;
  max-height: min(42vh, 420px);
  overflow: auto;
  outline: none;
}
.issue-line {
  justify-content: flex-end;
  gap: 8px;
}
.issue-header > strong:first-child {
  margin-right: auto;
}
.issue-provider {
  margin: 10px 0;
  border-top: 1px solid;
  padding-top: 10px;
  display: grid;
  gap: 6px;
}
.issue-time {
  font-size: 0.86em;
}
</style>

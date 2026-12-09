<script setup lang="ts">
import { formatTurkishDateTime } from '@/shared/utils/time'
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import type { WatcherStatus, WatcherPreferences } from '../api/watcher'
import { selectWatcherDetailFields } from '../models/watcherDetailFields'
const props = defineProps<{
  status: WatcherStatus
  preferences: WatcherPreferences
  preferencesLoading: boolean
}>()
const emit = defineEmits<{ outstanding: [value: boolean] }>()
const theme = useThemeVars()
const showOutstanding = computed(() => props.preferences.outstanding_only)
const detailFields = computed(() =>
  selectWatcherDetailFields(
    props.status.detail_fields,
    props.status.project_slugs,
    props.preferences.detail_fields,
    props.status.components,
    props.preferences.component_fields
  )
)
const completedCount = computed(() => props.status.subtasks.filter((task) => task.completed).length)
const displayed = computed(() =>
  props.status.subtasks.filter((task) => !showOutstanding.value || !task.completed)
)
const style = computed(() => ({
  '--detail-border': theme.value.borderColor,
  '--detail-muted': theme.value.textColor2,
  '--detail-radius': theme.value.borderRadius
}))
</script>
<template>
  <div class="details" :style="style">
    <n-text strong class="issue-title">{{ status.title }}</n-text>
    <n-flex align="center"
      ><n-tag :bordered="false" :type="status.issue_completed ? 'success' : 'warning'">{{
        status.status || 'Unknown status'
      }}</n-tag
      ><n-text>Checked {{ formatTurkishDateTime(status.checked_at, true) }}</n-text></n-flex
    >
    <dl v-if="detailFields.length" class="document-fields">
      <div v-for="field in detailFields" :key="field.id">
        <dt>{{ field.label }}</dt>
        <dd>{{ field.value || 'Not provided' }}</dd>
      </div>
    </dl>
    <section aria-label="Subtasks">
      <n-flex justify="space-between" align="center">
        <n-flex align="baseline" :size="8">
          <h3>Subtasks</h3>
          <n-text v-if="status.subtasks.length" depth="2"
            >{{ completedCount }} of {{ status.subtasks.length }} complete</n-text
          >
        </n-flex>
        <n-checkbox
          v-if="status.subtasks.length"
          :checked="showOutstanding"
          :disabled="preferencesLoading"
          @update:checked="emit('outstanding', $event)"
          >Outstanding only</n-checkbox
        >
      </n-flex>
      <n-empty
        v-if="!displayed.length"
        :description="
          status.subtasks.length ? 'All subtasks are complete' : 'No subtasks on this issue'
        "
      />
      <ul v-else class="subtask-list">
        <li v-for="task in displayed" :key="task.issue">
          <n-button
            class="subtask-key"
            text
            tag="a"
            type="primary"
            :href="task.jira_issue_url"
            target="_blank"
            rel="noopener noreferrer"
            >{{ task.issue }}</n-button
          >
          <n-text class="subtask-title">{{ task.title }}</n-text>
          <n-tag
            class="subtask-status"
            :type="task.completed ? 'success' : 'warning'"
            :bordered="false"
            size="small"
          >
            {{ task.status || 'Unknown' }}
          </n-tag>
        </li>
      </ul>
    </section>
  </div>
</template>
<style scoped>
.details {
  display: grid;
  container-type: inline-size;
  gap: 16px;
}
.issue-title {
  font-size: 18px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
h3 {
  margin: 0;
  font-size: 16px;
}
.document-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 16px;
  margin: 0;
  padding: 16px;
  border: 1px solid var(--detail-border);
  border-radius: var(--detail-radius);
}
dt {
  color: var(--detail-muted);
  font-size: 13px;
  margin-bottom: 4px;
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.subtask-list {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
  border-top: 1px solid var(--detail-border);
}
.subtask-list li {
  display: grid;
  grid-template-columns: minmax(0, 6rem) minmax(0, 1fr) fit-content(32%);
  align-items: center;
  gap: 4px 12px;
  min-height: 40px;
  padding: 4px 0;
  border-bottom: 1px solid var(--detail-border);
  overflow-wrap: anywhere;
}
.subtask-key {
  justify-self: start;
  max-width: 100%;
  white-space: normal;
  text-align: left;
}
.subtask-status {
  justify-self: end;
  max-width: 100%;
  height: auto;
  min-height: 22px;
  white-space: normal;
}
.subtask-status :deep(.n-tag__content) {
  min-width: 0;
}
@container (max-width: 440px) {
  .subtask-list li {
    grid-template-columns: minmax(0, 1fr) fit-content(48%);
    padding: 8px 0;
  }
  .subtask-title {
    grid-column: 1 / -1;
    grid-row: 2;
  }
  .subtask-key {
    min-height: 34px;
  }
}
</style>

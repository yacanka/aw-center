<template>
  <n-space vertical>
    <n-form @submit.prevent="search">
      <n-form-item label="Full-text search">
        <n-input
          ref="searchInput"
          v-model:value="text"
          clearable
          :maxlength="512"
          :disabled="busy"
          :input-props="{ 'aria-label': 'Full-text search' }"
          placeholder="Item number, name or description"
        />
      </n-form-item>
      <n-button
        attr-type="submit"
        type="primary"
        :disabled="disabled || !text.trim()"
        :loading="busy"
      >
        Search Teamcenter
      </n-button>
    </n-form>
    <RecoveryAlert
      v-if="error"
      :message="error"
      :code="errorCode"
      :busy="busy"
      :action-label="
        errorCode === 'TEAMCENTER_RESPONSE_TOO_LARGE'
          ? errorText('Narrow search', 'Aramayı daralt')
          : undefined
      "
      @action="searchInput?.focus()"
    />
    <template v-if="page">
      <n-space align="center">
        <n-text strong>{{ pageTitle }}</n-text>
        <n-text
          >{{ page.results.length ? page.start + 1 : 0 }}–{{ page.start + page.results.length }}
          {{ page.total === null ? '' : 'of ' + page.total }}</n-text
        >
        <n-button size="small" :disabled="busy || !history.length" @click="previous"
          >Previous</n-button
        >
        <n-button size="small" :disabled="busy || page.next_start === null" @click="next"
          >Next</n-button
        >
      </n-space>
      <n-data-table
        size="small"
        :columns="columns"
        :data="page.results"
        :scroll-x="1020"
        :row-key="rowKey"
        :max-height="410"
      />
    </template>
    <template v-if="selected">
      <n-divider />
      <n-text strong
        >{{ selected.name || selected.uid }} · {{ selected.type }} · {{ selected.uid }}</n-text
      >
      <n-text v-if="selected.description">{{ selected.description }}</n-text>
      <n-descriptions
        v-if="Object.keys(selected.cells).length"
        :column="narrow ? 1 : 2"
        bordered
        size="small"
      >
        <n-descriptions-item v-for="(value, key) in selected.cells" :key="key" :label="key">{{
          value
        }}</n-descriptions-item>
      </n-descriptions>
    </template>
    <n-form label-placement="top" :disabled="busy || disabled">
      <n-grid cols="1 720:2" responsive="self" :x-gap="12">
        <n-gi
          ><n-form-item label="Object UID">
            <n-input
              v-model:value="uid"
              :input-props="{ 'aria-label': 'Object UID' }"
              placeholder="Select a result or enter a UID"
            /> </n-form-item
        ></n-gi>
        <n-gi
          ><n-form-item label="Compare with UID">
            <n-input
              v-model:value="other"
              :input-props="{ 'aria-label': 'Compare with UID' }"
              placeholder="Second object or revision"
            /> </n-form-item
        ></n-gi>
      </n-grid>
      <n-form-item label="Properties (comma separated)">
        <n-input v-model:value="fields" :input-props="{ 'aria-label': 'Properties' }" />
      </n-form-item>
      <n-space>
        <n-button :disabled="!canRead || !properties.length" @click="inspect"
          >Read properties</n-button
        >
        <n-button
          :disabled="!canRead || !properties.length || !other.trim() || other.trim() === uid.trim()"
          @click="compare"
        >
          Compare
        </n-button>
        <n-button :disabled="!canRead" @click="whereUsed">Where used</n-button>
        <n-button :disabled="!canRead" @click="readWorkflow">Workflow status</n-button>
      </n-space>
      <n-form-item label="Linked objects">
        <n-select v-model:value="relation" :options="relations" aria-label="Relation" />
      </n-form-item>
      <n-button :disabled="!canRead" @click="related">Show linked objects</n-button>
    </n-form>
    <n-descriptions v-if="workflow" :column="narrow ? 1 : 2" bordered aria-live="polite">
      <n-descriptions-item label="Process stages">
        {{ workflow.stages.map((entry) => entry.label).join(', ') || 'None' }}
      </n-descriptions-item>
      <n-descriptions-item label="Release statuses">
        {{ workflow.release_statuses.map((entry) => entry.label).join(', ') || 'None' }}
      </n-descriptions-item>
    </n-descriptions>
    <n-data-table
      v-if="comparison"
      :columns="comparisonColumns"
      :data="comparison"
      :scroll-x="650"
      size="small"
    />
    <n-code v-if="detail" :code="JSON.stringify(detail, null, 2)" language="json" word-wrap />
  </n-space>
</template>

<script setup lang="ts">
import { useTeamcenterConnection } from '../composables/useConnectionPrompt'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, h, ref, watch } from 'vue'
import { NButton, NSpace, type DataTableColumns, type InputInst } from 'naive-ui'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  compareTeamcenterObjects,
  downloadTeamcenterDataset,
  getTeamcenterProperties,
  getTeamcenterWorkflow,
  relatedTeamcenterObjects,
  searchTeamcenter,
  whereUsedTeamcenter,
  type TeamcenterComparison,
  type TeamcenterHit,
  type TeamcenterObjectReference,
  type TeamcenterWorkflow,
  type TeamcenterPage
} from '@/features/integrations/api/teamcenter'

const props = defineProps<{ disabled: boolean; downloadsEnabled?: boolean }>()
const narrow = useMediaQuery('(max-width: 700px)')
const relations = [
  { value: 'revision_list', label: 'Item revisions' },
  { value: 'items_tag', label: 'Parent item' },
  { value: 'IMAN_specification', label: 'Specifications' },
  { value: 'IMAN_reference', label: 'References' },
  { value: 'IMAN_Rendering', label: 'Renderings' },
  { value: 'contents', label: 'Folder contents' },
  { value: 'ref_list', label: 'Dataset files' },
  { value: 'release_status_list', label: 'Release statuses' }
]
const text = ref('')
const busy = ref(false)
const error = ref<ErrorFeedback>('')
const errorCode = ref('')
const searchInput = ref<InputInst>()
watch(text, () => {
  if (errorCode.value === 'TEAMCENTER_RESPONSE_TOO_LARGE') error.value = ''
})
const page = ref<TeamcenterPage>()
const pageTitle = ref('')
const history = ref<number[]>([])
const uid = ref('')
const other = ref('')
const selected = ref<TeamcenterHit>()
const fields = ref('object_name, object_desc, release_status_list')
const relation = ref('IMAN_specification')
const detail = ref<Record<string, unknown>>()
const workflow = ref<TeamcenterWorkflow>()
const fileSource = ref<TeamcenterObjectReference>()
const comparison = ref<TeamcenterComparison[]>()
const properties = computed(() => [
  ...new Set(
    fields.value
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean)
  )
])
const canRead = computed(() => !props.disabled && !busy.value && Boolean(uid.value.trim()))
const object = computed(() => ({
  uid: uid.value.trim(),
  type: selected.value?.type || 'WorkspaceObject'
}))
const rowKey = (hit: TeamcenterHit) => hit.uid
const columns: DataTableColumns<TeamcenterHit> = [
  {
    title: 'Object UID',
    key: 'uid',
    width: 210,
    render: (hit) =>
      h(
        NButton,
        {
          text: true,
          type: 'primary',
          disabled: busy.value,
          onClick: () => select(hit)
        },
        () => hit.uid
      )
  },
  { title: 'Name', key: 'name', ellipsis: { tooltip: true } },
  { title: 'Revision', key: 'revision', width: 100 },
  { title: 'Type', key: 'type', width: 155, ellipsis: { tooltip: true } },
  { title: 'Release status', key: 'statuses', render: (hit) => hit.statuses.join(', ') },
  {
    title: 'Release date (TR)',
    key: 'released_at',
    width: 170,
    render: (hit) => (hit.released_at ? formatTurkishDateTime(hit.released_at) : '—')
  },
  {
    title: '',
    key: 'compare',
    width: 125,
    render: (hit) =>
      h(NSpace, { vertical: true, size: 'small' }, () => [
        fileSource.value && props.downloadsEnabled && hit.type === 'ImanFile'
          ? h(
              NButton,
              {
                size: 'small',
                disabled: busy.value || props.disabled,
                onClick: () => downloadFile(hit.uid)
              },
              () => 'Download'
            )
          : null,
        h(
          NButton,
          {
            size: 'small',
            disabled: busy.value || hit.uid === uid.value.trim(),
            onClick: () => {
              other.value = hit.uid
            }
          },
          () => 'Use as B'
        )
      ])
  }
]
const display = (values: string[] | null) =>
  values === null ? 'Unavailable' : JSON.stringify(values)
const comparisonColumns: DataTableColumns<TeamcenterComparison> = [
  { title: 'Property', key: 'property' },
  { title: 'Object A', key: 'left', render: (row) => display(row.left) },
  { title: 'Object B', key: 'right', render: (row) => display(row.right) },
  {
    title: 'Result',
    key: 'changed',
    render: (row) => (row.changed === null ? 'Unavailable' : row.changed ? 'Changed' : 'Same')
  }
]

function resetDetail() {
  detail.value = undefined
  workflow.value = undefined
  comparison.value = undefined
}
watch([uid, other, fields], resetDetail)
watch(uid, () => {
  if (uid.value !== selected.value?.uid) selected.value = undefined
})
function select(hit: TeamcenterHit) {
  selected.value = hit
  uid.value = hit.uid
  resetDetail()
}

const connection = useTeamcenterConnection()
async function run(action: () => Promise<void>) {
  if (busy.value || props.disabled) return
  busy.value = true
  error.value = ''
  errorCode.value = ''
  try {
    await connection.read(action)
  } catch (reason) {
    errorCode.value = getApiErrorCode(reason) ?? ''
    error.value = formatApiErrorFeedback(reason)
  } finally {
    busy.value = false
  }
}

type LoadPage = (start: number) => Promise<TeamcenterPage>
let loadPage: LoadPage
function openList(title: string, load: LoadPage, dataset?: TeamcenterObjectReference) {
  return run(async () => {
    const result = await load(0)
    fileSource.value = dataset
    pageTitle.value = title
    page.value = result
    history.value = []
    loadPage = load
    resetDetail()
  })
}
function search() {
  const query = text.value.trim()
  if (!query) return
  return openList(query, (start) => searchTeamcenter(query, start))
}
function related() {
  const source = object.value
  const name = relation.value
  return openList(
    source.uid + ' · ' + name,
    (start) => relatedTeamcenterObjects(source, name, start),
    name === 'ref_list' ? source : undefined
  )
}
function downloadFile(fileUid: string) {
  const dataset = fileSource.value
  if (dataset && props.downloadsEnabled)
    return run(() => downloadTeamcenterDataset(dataset, fileUid))
}
function readWorkflow() {
  resetDetail()
  return run(async () => {
    workflow.value = await getTeamcenterWorkflow(object.value)
  })
}
function next() {
  const current = page.value
  if (!current || current.next_start === null) return
  const offset = current.next_start
  return run(async () => {
    page.value = await loadPage(offset)
    history.value.push(current.start)
  })
}
function previous() {
  const offset = history.value.at(-1)
  if (offset === undefined) return
  return run(async () => {
    page.value = await loadPage(offset)
    history.value.pop()
  })
}
function compare() {
  resetDetail()
  return run(async () => {
    comparison.value = (
      await compareTeamcenterObjects([object.value, { uid: other.value.trim() }], properties.value)
    ).rows
  })
}
function inspect() {
  resetDetail()
  return run(async () => {
    detail.value = await getTeamcenterProperties([object.value], properties.value)
  })
}
function whereUsed() {
  resetDetail()
  return run(async () => {
    detail.value = await whereUsedTeamcenter([object.value])
  })
}
</script>

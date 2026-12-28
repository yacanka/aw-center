<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatTurkishDate } from '@/shared/utils/time'
import { computed, h, ref, onMounted } from 'vue'
import { useDdfAssessment } from '@/features/tools/composables/useDdfAssessment'
import { NButton, NDataTable, NSpace, NIcon, DataTableColumns, PaginationInfo } from 'naive-ui'
import { provideDdfController } from '@/features/tools/composables/ddfController'
import { popupStore } from '@/app/stores/popupStore'
import { canAssess, commentPreview, commentRows, type IDdf } from '@/features/tools/models/ddf'
import UpdateForm from '@/features/tools/components/ddf/DDFPopup.vue'
import UploadPopup from '@/features/tools/components/ddf/UploadPopup.vue'
import Details from '@/features/tools/components/ddf/DetailedInfo.vue'
import Graph from '@/features/tools/components/ddf/Graph.vue'
import {
  ChannelAdd24Regular,
  Add24Regular,
  DataBarVertical24Regular,
  Delete24Regular,
  Eye24Regular
} from '@vicons/fluent'
import { getDateFilterMenuFunc } from '@/shared/components/table/advancedFilterMenus'
import { getStringFilterMenuFunc } from '@/shared/components/table/valueFilterMenus'
import { getDateFilterFunc, getStringFilterFunc } from '@/shared/services/tableFilters'

const popup = popupStore()
const store = provideDdfController()
const { analyze, reconnectAi, openAiConnection, invalidate, conflictId } = useDdfAssessment(
  store,
  (data) => popup.open('Result', data, false)
)
const changedRecord = computed(() => store.getList.find((row) => row.id === conflictId.value))
function reviewChanges() {
  if (changedRecord.value && !store.listError) {
    popup.open('Comments', commentPreview(changedRecord.value))
    conflictId.value = undefined
  } else void fetchDdf()
}
const viewPopup = ref<InstanceType<typeof UpdateForm>>()
const uploadPopup = ref<InstanceType<typeof UploadPopup>>()
const graph = ref<InstanceType<typeof Graph>>()

const filterValue = ref<Record<string, any>>({})

const pagination = computed<Partial<PaginationInfo>>(() => ({
  page: store.currentPage,
  pageSize: store.pageSize,
  itemCount: store.pagination.count,
  showSizePicker: true,
  pageSizes: [10, 25, 50, 100]
}))

const onFilter = (attrib: string, filterData: unknown) => {
  filterValue.value[attrib] = filterData
  void fetchDdf(1)
}

const onClean = (attrib: string) => {
  onFilter(attrib, null)
}

const columns: DataTableColumns<IDdf> = [
  {
    type: 'expand',
    expandable: () => true,
    renderExpand: (row) => {
      return h(Details, { ddf: row })
    }
  },
  {
    title: 'Project',
    key: 'project',
    width: 300,
    filter: getStringFilterFunc('project'),
    renderFilterMenu: getStringFilterMenuFunc('project', filterValue, onFilter),
    ellipsis: {
      tooltip: true
    },
    resizable: true,
    minWidth: 200,
    maxWidth: 600
  },
  {
    title: 'Doc Name',
    key: 'doc_name',
    filter: getStringFilterFunc('doc_name'),
    renderFilterMenu: getStringFilterMenuFunc('doc_name', filterValue, onFilter),
    ellipsis: {
      tooltip: true
    },
    resizable: true,
    minWidth: 200,
    maxWidth: 600
  },
  {
    title: 'Doc No',
    key: 'doc_no',
    filter: getStringFilterFunc('doc_no'),
    renderFilterMenu: getStringFilterMenuFunc('doc_no', filterValue, onFilter),
    ellipsis: {
      tooltip: true
    },
    width: 120
  },
  {
    title: 'Doc Issue',
    key: 'doc_issue',
    filter: getStringFilterFunc('doc_issue'),
    renderFilterMenu: getStringFilterMenuFunc('doc_issue', filterValue, onFilter),
    ellipsis: {
      tooltip: true
    },
    width: 100
  },
  {
    title: 'Doc Date',
    key: 'date',
    render: (row) => formatTurkishDate(row.date),
    filter: getDateFilterFunc('date'),
    renderFilterMenu: getDateFilterMenuFunc('date', onFilter, onClean),
    width: 100
  },
  {
    title: 'Commentor',
    key: 'commentor',
    filter: getStringFilterFunc('commentor'),
    renderFilterMenu: getStringFilterMenuFunc('commentor', filterValue, onFilter),
    width: 140,
    ellipsis: {
      tooltip: true
    }
  },
  {
    title: 'Comments',
    key: 'comments',
    filter: (value, row) => {
      return commentRows(row.comments)?.some((comment) => comment.includes(String(value))) ?? false
    },
    width: 120,
    ellipsis: {
      tooltip: true
    },
    render(row: IDdf) {
      return h(
        NButton,
        {
          ghost: true,
          size: 'small',
          onClick: () => popup.open('Comments', commentPreview(row))
        },
        {
          default: () => 'Show'
        }
      )
    }
  },
  {
    title: 'Action',
    key: 'actions',
    minWidth: 120,
    render(row: IDdf) {
      return h(
        NSpace,
        {},
        {
          default: () => [
            h(
              NButton,
              {
                ghost: true,
                size: 'small',
                type: 'info',
                'aria-label': 'View document',
                renderIcon: () => h(Eye24Regular),
                onClick: () => {
                  viewPopup.value?.openModal(row, 'view')
                }
              },
              { default: () => null }
            ),
            h(
              NButton,
              {
                ghost: true,
                size: 'small',
                type: 'error',
                'aria-label': 'Delete document',
                disabled: store.saving,
                renderIcon: () => h(Delete24Regular),
                onClick: () => {
                  window.$dialog.error({
                    title: 'Delete',
                    content: 'Are you sure to delete?',
                    positiveText: 'Yes',
                    negativeText: 'No',
                    onPositiveClick: async () => (await store.deleteDdf(row.id)).ok
                  })
                }
              },
              { default: () => null }
            ),
            h(
              NButton,
              {
                ghost: true,
                size: 'small',
                type: 'warning',
                disabled: !canAssess(row),
                loading: store.isAssessing(row.id),
                onClick: () => analyze(row)
              },
              { default: () => 'Analyze' }
            )
          ]
        }
      )
    }
  }
]

function fetchDdf(page = store.currentPage, pageSize = store.pageSize) {
  invalidate()
  return store.fetchDdf({
    ...filterValue.value,
    page,
    page_size: pageSize
  })
}

function rowKey(row: IDdf) {
  return row.id
}

function deleteAllDdfs() {
  window.$dialog.error({
    title: 'Delete',
    content: 'Are you sure to delete all DDF?',
    positiveText: 'Yes',
    negativeText: 'No',
    onPositiveClick: async () => (await store.deleteDdfs()).ok
  })
}

onMounted(() => fetchDdf())
</script>

<template>
  <RecoveryAlert
    v-if="conflictId && !store.listError"
    code="DDF_ASSESSMENT_CONFLICT"
    :message="
      errorText(
        'The comments changed. Review them before starting a new assessment.',
        'Yorumlar değişti. Yeni bir değerlendirme başlatmadan önce güncel yorumları inceleyin.'
      )
    "
    :action-label="
      changedRecord
        ? errorText('Review current comments', 'Güncel yorumları incele')
        : errorText('Refresh list', 'Listeyi yenile')
    "
    :busy="store.loading"
    @action="reviewChanges"
  />
  <n-alert v-if="reconnectAi" type="warning" role="alert">
    {{
      errorText(
        'Connect AI Chat to run a DDF assessment.',
        'DDF değerlendirmesi için AI bağlantısı kurun.'
      )
    }}
    <n-button text type="primary" @click="openAiConnection">{{
      errorText('Connect AI Chat', 'AI bağlantısı kur')
    }}</n-button>
  </n-alert>
  <n-flex justify="space-between">
    <n-flex>
      <n-button @click="uploadPopup?.setActive(true)" :disabled="store.saving">
        <template #icon>
          <n-icon size="24">
            <ChannelAdd24Regular />
          </n-icon>
        </template>
        Import
      </n-button>
      <n-button @click="viewPopup?.openModal(undefined, 'new')" :disabled="store.saving">
        <template #icon>
          <n-icon size="24">
            <Add24Regular />
          </n-icon>
        </template>
        New
      </n-button>
      <n-button
        @click="graph?.openModal(store.getList)"
        :disabled="!!store.listError || store.isLoading"
      >
        <template #icon>
          <n-icon size="24">
            <DataBarVertical24Regular />
          </n-icon>
        </template>
        Summary
      </n-button>
    </n-flex>
    <n-flex>
      <n-button ghost type="error" @click="deleteAllDdfs" :disabled="store.saving">
        <template #icon>
          <n-icon size="24">
            <Delete24Regular />
          </n-icon>
        </template>
        Delete All
      </n-button>
    </n-flex>
  </n-flex>
  <n-alert v-if="store.listError" type="error" role="alert">
    <ErrorMessage :message="store.listError" />
    <n-button :loading="store.isLoading" @click="store.fetchDdf()">Retry</n-button>
  </n-alert>
  <n-flex v-else justify="end">
    <n-text> <strong>Total: </strong>{{ store.pagination.count }} </n-text>
  </n-flex>
  <n-data-table
    :loading="store.isLoading"
    striped
    type="expand"
    :tree="true"
    :columns="columns"
    :data="store.listError ? [] : store.getList"
    remote
    :pagination="store.listError ? false : pagination"
    :scroll-x="1350"
    :row-key="rowKey"
    @update:page="fetchDdf"
    @update:page-size="(size: number) => fetchDdf(1, size)"
  />
  <UpdateForm ref="viewPopup" />
  <UploadPopup ref="uploadPopup" @saved="viewPopup?.openModal($event, 'view')" />
  <Graph ref="graph" />
</template>

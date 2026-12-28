<script setup lang="ts">
import { formatTurkishDateTime } from '@/shared/utils/time'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { fetchJobs } from '@/features/jobs/api/jobs'
import { showErrorMessage } from '@/shared/services/notify'
import { computed, defineAsyncComponent, h, ref, reactive, watch } from 'vue'
import { NUpload, NUploadDragger, NButton, NCard, NDataTable } from 'naive-ui'
import type { NotificationType, UploadFileInfo, UploadInst } from 'naive-ui'
import { useRouter } from 'vue-router'
import { IAttachment, IMsg } from '@/features/tools/models/outlook'
import { saveBlobAsFile } from '@/shared/services/download'
import { downloadOutlookAttachmentBlob } from '@/features/tools/api/outlookAttachmentFiles'
import { isPdfAttachment } from '@/features/tools/api/outlookAttachmentPolicy'
import { parseOutlookMessage } from '@/features/tools/api/outlookMessages'

const router = useRouter()
const EcrMailTask = defineAsyncComponent(
  () => import('@/features/integrations/jira/components/EcrMailTask.vue')
)
const inMailTask = computed(() => router.currentRoute?.value.query.task === 'ecr')
const fileList = ref<UploadFileInfo[]>([])
const upload = ref<UploadInst>()
const source = ref<File>()
const latestExtraction = ref('')
const reading = ref(false)
const validFile = computed(() => {
  const file = fileList.value[0]?.file
  return !!file?.size && /\.msg$/i.test(file.name)
})
const msg = ref<null | IMsg>(null)
const pdfCount = computed(() => msg.value?.attachments.filter(isPdfAttachment).length ?? 0)
const taskStatus = ref<{
  visible: boolean
  title: string
  status: NotificationType | ''
  description: string
  module: string
}>({
  visible: false,
  title: '',
  status: '',
  description: '',
  module: ''
})

const downloads = reactive(new Map<string, 'pending' | 'downloaded' | 'expired' | 'unavailable'>())
const unavailable = computed(() =>
  Array.from(downloads.values()).some((state) => state === 'unavailable' || state === 'expired')
)
const pendingDownload = computed(() => Array.from(downloads.values()).includes('pending'))

// Parsing a message does not create a Word job. Only link to the user's actual latest extraction.
watch(unavailable, async (needed, _, onCleanup) => {
  latestExtraction.value = ''
  if (!needed) return
  let current = true
  onCleanup(() => {
    current = false
  })
  try {
    const { results } = await fetchJobs(1, 1, { kind: 'outlook.extract_word_attachment' })
    const job = results[0]
    if (current && job?.kind === 'outlook.extract_word_attachment') latestExtraction.value = job.id
  } catch {
    // The Job Center link remains available even when this optional shortcut cannot be verified.
  }
})

// Returning to the message must not offer to start the same consumed attachments again.
watch(inMailTask, (active) => {
  if (!active && taskStatus.value.status === 'success' && downloads.size) {
    taskStatus.value.status = ''
  }
})

const columns = [
  { title: 'Name', key: 'name' },
  {
    title: 'Size',
    key: 'size',
    render: (row: IAttachment) => `${(row.size / 1024).toFixed(1)} KB`
  },
  { title: 'MIME', key: 'mime' },
  {
    title: 'Actions',
    key: 'action',
    render: (row: IAttachment) => {
      if (row.download_capability) {
        const state = downloads.get(row.download_capability)
        if (state === 'downloaded')
          return errorText(
            'Downloaded. Read the message again for another copy.',
            'İndirildi. Yeni bir kopya için iletiyi yeniden okuyun.'
          )
        if (state === 'expired')
          return errorText('Expired or already used.', 'Süresi doldu veya daha önce kullanıldı.')
        if (state === 'unavailable') return errorText('Unavailable', 'İndirilemiyor')
        return h(
          NButton,
          {
            text: true,
            type: 'primary',
            loading: state === 'pending',
            onClick: () => download(row)
          },
          () => 'Download'
        )
      }
      return '—'
    }
  }
]

function classifyWithMsgSubject(str: string) {
  if (!str || typeof str !== 'string') return null

  const rules = [
    {
      regex: /crb\s+\d+/i, // regex: /^[a-zçğıöşü]+\s+crb+\s+\d+\s+call$/i,
      module: 'ecr',
      label: 'CRB CALL detected',
      message: 'Review each ECR before publishing to JIRA.'
    }
  ]

  for (const rule of rules) {
    if (rule.regex.test(str.trim())) {
      return {
        matched: true,
        module: rule.module,
        label: rule.label,
        description: rule.message,
        original: str.trim()
      }
    }
  }

  return null
}

function runMailTask(message: IMsg) {
  const classified = classifyWithMsgSubject(message.mail.subject)
  if (classified) {
    taskStatus.value.status = 'success'
    taskStatus.value.title = classified.label
    taskStatus.value.description = classified.description
    taskStatus.value.module = classified.module
  } else {
    window.$message.warning(
      errorText(
        'The message subject does not match a supported task. You can still download its attachments.',
        'İletinin konusu desteklenen bir işlemle eşleşmedi. Ekleri yine de indirebilirsiniz.'
      )
    )
  }
}

async function download(attachment: IAttachment): Promise<void> {
  const key = attachment.download_capability
  if (!key || downloads.has(key)) return
  downloads.set(key, 'pending')
  try {
    saveBlobAsFile(await downloadOutlookAttachmentBlob(attachment), attachment.name)
    downloads.set(key, 'downloaded')
  } catch (error) {
    // Even a lost response may have consumed this one-use capability.
    const status = (error as { response?: { status?: number } } | null)?.response?.status
    downloads.set(key, status === 404 || status === 409 ? 'expired' : 'unavailable')
    taskStatus.value.status = ''
  }
}

async function sendFile() {
  const file = fileList.value.length ? fileList.value[0]?.file : source.value
  if (!file?.size || !/\.msg$/i.test(file.name) || reading.value || pendingDownload.value) return
  source.value = file
  reading.value = true
  taskStatus.value.status = ''
  if (fileList.value.length) msg.value = null
  const fd = new FormData()
  fd.append('file', file)

  try {
    window.$loadingBar.start()
    const res = await parseOutlookMessage(fd)
    downloads.clear()
    msg.value = res
    runMailTask(res)
    fileList.value = []
  } catch (error) {
    showErrorMessage(formatApiErrorFeedback(error))
    window.$loadingBar.error()
  } finally {
    reading.value = false
    window.$loadingBar.finish()
  }
}

function startTask() {
  if (!msg.value) return
  void router.push({ name: 'acceleratorOutlook', query: { task: taskStatus.value.module } })
}

function markConsumed(key: string) {
  downloads.set(key, 'downloaded')
}
</script>

<template>
  <EcrMailTask v-if="inMailTask" :message="msg" @consumed="markConsumed" />
  <n-space v-else vertical size="large">
    <n-card>
      <n-flex justify="space-between" align="center">
        <n-h2 style="margin: 0">Outlook Task</n-h2>
        <n-button @click="router.push({ name: 'jobs' })">Open Job Center</n-button>
      </n-flex>
    </n-card>
    <n-alert
      v-if="!fileList.length && taskStatus.status"
      :title="taskStatus.title"
      :type="taskStatus.status"
      closable
    >
      <n-text> {{ taskStatus.description }} </n-text>
      <n-flex justify="center" style="margin: 8px">
        <n-button
          v-if="taskStatus.status == 'success'"
          :disabled="reading || pendingDownload"
          @click="startTask"
        >
          {{
            pdfCount
              ? 'Review ' + pdfCount + (pdfCount === 1 ? ' PDF' : ' PDFs')
              : 'Choose an ECR PDF'
          }}
        </n-button>
      </n-flex>
    </n-alert>
    <n-card title="Read Outlook message">
      <NUpload
        ref="upload"
        v-model:file-list="fileList"
        accept=".msg"
        :max="1"
        :show-file-list="true"
        :disabled="reading || pendingDownload"
        :default-upload="false"
      >
        <NUploadDragger> Choose or drop an Outlook .msg file here </NUploadDragger>
      </NUpload>
      <n-text v-if="fileList.length && !validFile" type="error" role="alert">{{
        errorText('Choose a non-empty .msg file.', 'Boş olmayan bir .msg dosyası seçin.')
      }}</n-text>
      <n-button
        v-if="fileList.length"
        type="primary"
        :loading="reading"
        :disabled="!validFile"
        @click="sendFile"
        >Read message</n-button
      >
    </n-card>

    <n-card v-if="msg && !fileList.length" title="Mail Info">
      <div>
        <div><b>Subject:</b> {{ msg.mail.subject }}</div>
        <div><b>From:</b> {{ msg.mail.sender }}</div>
        <n-flex class="mail-address-row">
          <b>To:</b>
          <div class="mail-address app-long-content">{{ msg.mail.to }}</div>
        </n-flex>
        <n-flex class="mail-address-row">
          <b>CC:</b>
          <div class="mail-address app-long-content">{{ msg.mail.cc }}</div>
        </n-flex>
        <div><b>Date:</b> {{ formatTurkishDateTime(msg.mail.date, true) }}</div>
      </div>
      <div v-if="msg.mail.body_plain">
        <n-collapse arrow-placement="right">
          <n-collapse-item title="Body" name="body" display-directive="if">
            <n-card>
              <pre class="app-preformatted">{{ msg.mail.body_plain }}</pre>
            </n-card>
          </n-collapse-item>
        </n-collapse>
      </div>
    </n-card>

    <n-card v-if="msg && !fileList.length" title="Attachments">
      <RecoveryAlert
        v-if="unavailable"
        :message="
          errorText(
            'This attachment is no longer available for download.',
            'Ek artık indirilemiyor.'
          )
        "
        :busy="reading || pendingDownload"
        :action-label="
          source
            ? errorText('Read message again', 'İletiyi yeniden oku')
            : errorText('Choose MSG file', 'MSG dosyasını seç')
        "
        :secondary-label="
          latestExtraction
            ? errorText('Open latest Word extraction', 'Son Word çıkarma işini aç')
            : undefined
        "
        @secondary="router.push({ name: 'jobs', query: { job: latestExtraction } })"
        @action="source ? sendFile() : upload?.openOpenFileDialog()"
      />
      <NDataTable :columns="columns" :data="msg.attachments" :bordered="false" :scroll-x="720" />
    </n-card>
  </n-space>
</template>

<style scoped>
pre {
  padding: 8px;
  border-radius: 6px;
}

.mail-address-row {
  align-items: flex-start;
  flex-wrap: nowrap;
  margin-block: 6px;
  min-width: 0;
}

.mail-address {
  flex: 1;
  max-height: 100px;
  overflow: auto;
}
</style>

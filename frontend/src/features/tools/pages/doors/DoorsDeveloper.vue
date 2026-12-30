<template>
  <n-space vertical size="large">
    <n-card title="Developer / DOORS Automation Jobs">
      <n-alert :type="worker?.available ? 'success' : 'warning'" title="Windows worker execution">
        {{ doorsReadiness(worker) }}
      </n-alert>
      <n-form label-placement="top" style="margin-top: 16px">
        <n-grid cols="1 700:2" item-responsive responsive="screen" :x-gap="16">
          <n-form-item-gi label="Module path">
            <n-input
              v-model:value="modulePath"
              :maxlength="1024"
              placeholder="/Project/Folder/Module"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Absolute number">
            <n-input-number
              v-model:value="absoluteNumber"
              :min="1"
              :max="2147483647"
              placeholder="Required for updates"
              style="width: 100%"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Create position">
            <n-select
              v-model:value="position"
              :options="positionOptions"
              placeholder="Required for new objects"
            />
          </n-form-item-gi>
          <n-form-item-gi v-if="position && position !== 'first'" label="Relative absolute number">
            <n-input-number
              v-model:value="relativeAbsoluteNumber"
              :min="1"
              :max="2147483647"
              style="width: 100%"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Scalar attributes JSON" span="1 700:2">
            <n-input
              v-model:value="attributesJson"
              type="textarea"
              :placeholder="attributesExample"
              :autosize="{ minRows: 3 }"
            />
          </n-form-item-gi>
        </n-grid>
      </n-form>
      <n-text v-if="!modulePath.trim()" role="status">Enter a module path to check access.</n-text>
      <n-text v-else-if="!attributesJson.trim()" role="status"
        >To update or create objects, enter the attributes you want to write.</n-text
      >
      <n-alert v-else-if="attributes.error" type="error">{{ attributes.error }}</n-alert>
      <n-text v-else role="status">
        {{ Object.keys(attributes.values ?? {}).length }} attributes ready.
        <template v-if="!validNumber(absoluteNumber)"
          >Enter the object number for an update.</template
        >
        <template v-if="!position">Choose a position for a new object.</template>
        <template v-else-if="position !== 'first' && !validNumber(relativeAbsoluteNumber)"
          >Enter a relative object number to create here.</template
        >
      </n-text>
      <n-space>
        <n-button :loading="statusLoading" @click="loadStatus">{{
          errorText('Refresh worker status', 'İşçi durumunu yenile')
        }}</n-button>
        <n-button :disabled="!canQueue" :loading="busy === 'check'" @click="queueModuleCheck">
          Queue module check
        </n-button>
        <n-button
          type="warning"
          :disabled="uncertain || !canQueue || !validNumber(absoluteNumber) || !attributes.values"
          :loading="busy === 'update'"
          @click="queueObjectUpdate"
        >
          Queue object update
        </n-button>
        <n-button
          type="error"
          :disabled="
            uncertain ||
            !canQueue ||
            !position ||
            (position !== 'first' && !validNumber(relativeAbsoluteNumber)) ||
            !attributes.values
          "
          :loading="busy === 'create'"
          @click="queueObjectCreate"
        >
          Queue object create
        </n-button>
      </n-space>
    </n-card>

    <n-alert v-if="lastError || errorMessage" type="error">
      <ErrorMessage :message="lastError || errorMessage" />
    </n-alert>
    <PageJobStatus
      :job="job"
      :hide-job-center="uncertain"
      :cancelling="cancelling"
      :downloading="downloading"
      @cancel="cancel"
      @download="download"
      @open="openJobCenter"
    />
    <n-button v-if="uncertain" type="primary" @click="openJobCenter">{{
      errorText('Open job to verify the target', 'Hedefi doğrulamak için işi aç')
    }}</n-button>
    <n-card v-if="job?.status === 'succeeded'" title="DOORS operation result">
      <n-space vertical>
        <n-text v-if="resultLoading">Loading operation result…</n-text>
        <n-alert v-if="resultError" type="error">
          <ErrorMessage :message="resultError" />
          <n-button :loading="resultLoading" @click="loadResult(job)"
            >Retry loading result</n-button
          >
        </n-alert>
        <template v-if="result">
          <n-alert
            :type="result.operation_result.outcome === 'negative' ? 'warning' : 'success'"
            :title="resultTitle"
          >
            {{ result.operation_result.message }}
          </n-alert>
          <n-text>Result code: {{ result.operation_result.code }}</n-text>
          <n-text>Module: {{ result.operation_result.input.module_path }}</n-text>
          <n-text v-if="result.absolute_number">Object: {{ result.absolute_number }}</n-text>
          <n-button v-if="result.absolute_number" @click="useResultObject">
            Use this object for the next operation
          </n-button>
          <n-button
            v-else-if="
              result.accessible && modulePath.trim() !== result.operation_result.input.module_path
            "
            @click="modulePath = result.operation_result.input.module_path"
          >
            Use this module
          </n-button>
          <n-text>Input</n-text>
          <n-code :code="inputText" language="json" word-wrap />
          <n-text>Output</n-text>
          <n-code :code="outputText" language="json" word-wrap />
        </template>
      </n-space>
    </n-card>
    <DoorsBaselines :module-path="modulePath.trim()" :enabled="canQueue && !uncertain" />
  </n-space>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import DoorsBaselines from './DoorsBaselines.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { doorsReadiness } from '@/features/tools/models/doorsReadiness'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import {
  enqueueDoorsModuleCheck,
  enqueueDoorsObjectCreate,
  enqueueDoorsObjectUpdate,
  fetchDoorsStatus,
  fetchDoorsDeveloperResult,
  type DoorsDeveloperResult,
  type DoorsStatus,
  type DoorsPosition,
  type DoorsScalarAttributes
} from '@/features/integrations/api/doorsAutomation'
import type { Job } from '@/features/jobs/api/jobs'

type Operation = 'check' | 'update' | 'create'

const {
  job,
  active,
  cancelling,
  downloading,
  errorMessage,
  cancel,
  download,
  openJobCenter,
  setJob
} = usePageJob('doors_developer_job')
const modulePath = ref('')
const uncertain = computed(() => job.value?.status === 'reconciliation_required')
const absoluteNumber = ref<number | null>(null)
const position = ref<DoorsPosition | null>(null)
const relativeAbsoluteNumber = ref<number | null>(null)
const attributesExample = '{\n  "Object Heading": "Heading",\n  "Object Text": "Description"\n}'
const attributesJson = ref('')
const attributes = computed(readScalarAttributes)

function validNumber(value: number | null): value is number {
  return value !== null && Number.isInteger(value) && value > 0 && value <= 2147483647
}
const worker = ref<DoorsStatus | null>(null)
const statusLoading = ref(false)
const busy = ref<Operation | null>(null)
const lastError = ref<ErrorFeedback>('')
const result = ref<DoorsDeveloperResult | null>(null)
const resultLoading = ref(false)
const resultError = ref<ErrorFeedback>('')
let disposed = false
const submissions = {
  check: useIdempotentAction(),
  update: useIdempotentAction(),
  create: useIdempotentAction()
}

const positionOptions = ['first', 'after', 'before', 'below', 'below_last'].map((value) => ({
  label: value,
  value
}))
const canQueue = computed(() =>
  Boolean(
    worker.value?.available &&
    !statusLoading.value &&
    modulePath.value.trim() &&
    !busy.value &&
    !active.value &&
    !resultLoading.value
  )
)
const inputText = computed(() => JSON.stringify(result.value?.operation_result.input, null, 2))
const outputText = computed(() => {
  if (!result.value) return ''
  const { operation_result: metadata, ...output } = result.value
  return JSON.stringify({ ...output, code: metadata.code, outcome: metadata.outcome }, null, 2)
})
const resultTitle = computed(() => {
  if (result.value?.operation_result.operation === 'check_module') {
    return result.value.accessible
      ? 'Module found and readable'
      : 'Module not found or no read access'
  }
  return result.value?.operation_result.operation === 'create_object'
    ? 'Object created'
    : 'Attributes updated'
})

onMounted(loadStatus)
onBeforeUnmount(() => {
  disposed = true
})
watch(
  () => [job.value?.id, job.value?.status],
  () => {
    result.value = null
    resultError.value = ''
    if (job.value?.status === 'succeeded') void loadResult(job.value)
  }
)

async function loadResult(completedJob: Job): Promise<void> {
  resultLoading.value = true
  resultError.value = ''
  try {
    const loaded = await fetchDoorsDeveloperResult(completedJob)
    if (!disposed && job.value?.id === completedJob.id) result.value = loaded
  } catch (error) {
    if (!disposed && job.value?.id === completedJob.id)
      resultError.value = formatApiErrorFeedback(error)
  } finally {
    if (!disposed && job.value?.id === completedJob.id) resultLoading.value = false
  }
}

function useResultObject(): void {
  if (!result.value?.absolute_number) return
  modulePath.value = result.value.operation_result.input.module_path
  absoluteNumber.value = result.value.absolute_number
  relativeAbsoluteNumber.value = result.value.absolute_number
}

async function loadStatus(): Promise<void> {
  if (statusLoading.value) return
  statusLoading.value = true
  lastError.value = ''
  try {
    worker.value = await fetchDoorsStatus()
  } catch (error) {
    worker.value = null
    lastError.value = formatApiErrorFeedback(error)
  } finally {
    statusLoading.value = false
  }
}

async function queueModuleCheck(): Promise<void> {
  const input = { module_path: modulePath.value.trim() }
  await queue('check', input, (key) => enqueueDoorsModuleCheck(input.module_path, key))
}

async function queueObjectUpdate(): Promise<void> {
  if (!attributes.value.values || !validNumber(absoluteNumber.value)) return
  const input = {
    module_path: modulePath.value.trim(),
    absolute_number: absoluteNumber.value,
    attributes: attributes.value.values
  }
  await queue('update', input, (key) => enqueueDoorsObjectUpdate(input, key))
}

async function queueObjectCreate(): Promise<void> {
  if (
    !attributes.value.values ||
    !position.value ||
    (position.value !== 'first' && !validNumber(relativeAbsoluteNumber.value))
  )
    return
  const input = {
    module_path: modulePath.value.trim(),
    position: position.value,
    ...(position.value === 'first'
      ? {}
      : { relative_absolute_number: relativeAbsoluteNumber.value! }),
    attributes: attributes.value.values
  }
  await queue('create', input, (key) => enqueueDoorsObjectCreate(input, key))
}

async function queue(
  operation: Operation,
  input: object,
  action: (idempotencyKey: string) => Promise<Job>
): Promise<void> {
  if (!canQueue.value || (uncertain.value && operation !== 'check')) return
  const fingerprint = JSON.stringify(input)

  busy.value = operation
  lastError.value = ''
  try {
    setJob(await submissions[operation].run(fingerprint, action))
    lastError.value = ''
    window.$message.success('DOORS automation job queued.')
  } catch (error) {
    lastError.value = formatApiErrorFeedback(error)
  } finally {
    busy.value = null
  }
}

function readScalarAttributes(): { values?: DoorsScalarAttributes; error?: string } {
  try {
    const parsed: unknown = JSON.parse(attributesJson.value)
    if (
      !isRecord(parsed) ||
      Object.keys(parsed).length === 0 ||
      Object.keys(parsed).length > 50 ||
      Object.keys(parsed).some(
        (name) => !name.trim() || name.length > 256 || name.includes('\0')
      ) ||
      Object.values(parsed).some((value) => !isScalar(value))
    ) {
      throw new Error('Use a JSON object containing 1-50 scalar attributes.')
    }
    return { values: parsed as DoorsScalarAttributes }
  } catch (error) {
    return {
      error:
        error instanceof SyntaxError
          ? errorText(
              'The attributes are not valid JSON. Use double quotes for names and text, and check commas and braces.',
              'Öznitelikler geçerli JSON olmalı. Ad ve metinlerde çift tırnak kullanın, virgül ve parantezleri kontrol edin.'
            )
          : errorText(
              'Use a JSON object with 1–50 attributes. Values can be text, numbers, true, false or null.',
              '1–50 öznitelik içeren bir JSON nesnesi kullanın. Değerler metin, sayı, true, false veya null olabilir.'
            )
    }
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Object.prototype.toString.call(value) === '[object Object]'
}

function isScalar(value: unknown): boolean {
  return (
    value === null ||
    typeof value === 'boolean' ||
    Number.isFinite(value) ||
    (typeof value === 'string' && !value.includes('\0'))
  )
}
</script>

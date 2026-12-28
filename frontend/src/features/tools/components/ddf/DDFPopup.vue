<template>
  <n-modal
    v-model:show="showModal"
    preset="card"
    title="Document Information"
    :mask-closable="!saving"
    :closable="!saving"
    :close-on-esc="!saving"
    class="app-modal app-modal--large"
  >
    <template #header-extra>
      <n-button
        v-if="popupMode == 'view'"
        ghost
        type="warning"
        aria-label="Edit document"
        @click="popupMode = 'update'"
        size="small"
        style="margin: 10px"
      >
        <template #icon>
          <Edit24Regular />
        </template>
      </n-button>
    </template>
    <n-form ref="formRef" :model="ddf" :rules="rules">
      <n-grid responsive="self" item-responsive :x-gap="12" :cols="12">
        <n-form-item-gi span="0:12 760:3" path="project" label="Project">
          <n-input v-model:value="ddf.project" @keydown.enter.prevent :readonly="readOnly" />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 760:4" path="doc_name" label="Doc Name">
          <n-input v-model:value="ddf.doc_name" @keydown.enter.prevent :readonly="readOnly" />
        </n-form-item-gi>

        <n-form-item-gi span="0:12 760:2" path="doc_no" label="Doc No">
          <n-input v-model:value="ddf.doc_no" @keydown.enter.prevent :readonly="readOnly" />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 760:1" path="doc_issue" label="Doc Issue">
          <n-input v-model:value="ddf.doc_issue" @keydown.enter.prevent :readonly="readOnly" />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 760:2" path="date" label="Date">
          <n-date-picker
            :formatted-value="ddf.date || null"
            value-format="yyyy-MM-dd"
            @update:formatted-value="(value: string) => (ddf.date = value)"
            type="date"
            format="dd.MM.yyyy"
            :firstDayOfWeek="0"
            :disabled="readOnly"
          />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 760:3" path="commentor" label="Commentor">
          <n-input v-model:value="ddf.commentor" @keydown.enter.prevent :readonly="readOnly" />
        </n-form-item-gi>
        <n-form-item-gi span="0:12 760:9" path="path" label="Reference Path">
          <n-input
            v-model:value="ddf.path"
            placeholder="Path"
            :readonly="readOnly"
            @click="popupMode == 'view' ? copyToClipboard() : null"
            @keydown.enter.prevent
          />
        </n-form-item-gi>
      </n-grid>
      <n-collapse>
        <n-collapse-item title="Comments" name="comments">
          <n-alert v-if="unsupported" type="warning">
            This document contains an unsupported comment format. Other fields can still be edited.
          </n-alert>
          <n-alert v-else-if="needsConversion" type="info">
            This document uses the previous comment format. Convert and save the comments before
            analysis.
            <n-button v-if="!readOnly" @click="converting = true">Convert comments</n-button>
          </n-alert>
          <n-dynamic-input
            v-if="!unsupported"
            v-model:value="ddf.comments"
            :disabled="readOnly || needsConversion"
            :on-create="createComment"
          >
            <template #create-button-default> Add Comment </template>
            <template #default="{ value }">
              <n-grid responsive="self" item-responsive cols="13" x-gap="16">
                <n-grid-item span="0:13 760:1">
                  <n-input
                    v-model:value="value[0]"
                    placeholder="No"
                    :readonly="readOnly || needsConversion"
                  />
                </n-grid-item>
                <n-grid-item span="0:13 760:2">
                  <n-input
                    v-model:value="value[1]"
                    placeholder="Relevant Section"
                    :readonly="readOnly || needsConversion"
                  />
                </n-grid-item>

                <n-grid-item span="0:13 760:5">
                  <n-input
                    type="textarea"
                    v-model:value="value[2]"
                    placeholder="Comment"
                    @keydown.enter.prevent
                    :readonly="readOnly || needsConversion"
                  />
                </n-grid-item>
                <n-grid-item span="0:13 760:5">
                  <n-input
                    type="textarea"
                    v-model:value="value[3]"
                    placeholder="Response"
                    @keydown.enter.prevent
                    :readonly="readOnly || needsConversion"
                  />
                </n-grid-item>
              </n-grid>
            </template>
          </n-dynamic-input>
        </n-collapse-item>
      </n-collapse>
    </n-form>

    <template #action>
      <n-button
        v-if="popupMode !== 'view'"
        :type="popupMode === 'new' ? 'success' : 'warning'"
        :loading="saving"
        @click="save(formRef)"
      >
        {{ popupMode === 'new' ? 'New' : 'Update' }}
      </n-button>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { useTemplateRef } from 'vue'
import { type FormInst, type FormRules, NModal, NCollapse, NCollapseItem } from 'naive-ui'
import { Edit24Regular } from '@vicons/fluent'
import { createComment } from '@/features/tools/models/ddf'
import { useDdfEditor } from '@/features/tools/composables/useDdfEditor'

const formRef = useTemplateRef<FormInst>('formRef')
const {
  ddf,
  popupMode,
  showModal,
  readOnly,
  saving,
  unsupported,
  needsConversion,
  converting,
  openModal,
  save
} = useDdfEditor()

const required = { required: true, trigger: 'blur' }
const rules: FormRules = {
  project: required,
  doc_name: required,
  doc_no: required,
  doc_issue: required,
  date: required,
  commentor: required
}

async function copyToClipboard() {
  if (!ddf.value.path) return
  try {
    await navigator.clipboard.writeText(ddf.value.path)
    window.$message.success('Path Copied')
  } catch {
    window.$message.error(
      errorText(
        'The reference path could not be copied. Select the path and press Ctrl+C.',
        'Referans yolu kopyalanamadı. Yolu seçip Ctrl+C ile kopyalayın.'
      )
    )
  }
}

defineExpose({ openModal })
</script>

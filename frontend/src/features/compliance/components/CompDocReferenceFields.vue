<template>
  <n-card title="References" size="small">
    <n-grid responsive="self" item-responsive :x-gap="12" :y-gap="4" :cols="12">
      <n-form-item-gi span="0:12 700:9" path="document_no" label="Document No">
        <n-input
          v-model:value="compdoc.document_no"
          maxlength="64"
          :readonly="readonly"
          :status="changed('document_no')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:3" path="document_issue" label="Document Issue">
        <n-input
          v-model:value="compdoc.document_issue"
          maxlength="255"
          :readonly="readonly"
          :status="changed('document_issue')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:2" path="cat" label="Cat">
        <n-input
          v-model:value="compdoc.cat"
          maxlength="12"
          :readonly="readonly"
          :status="changed('cat')"
          @keydown.enter.prevent
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:4" path="moc" label="MoC">
        <n-select
          :value="methods"
          :options="methodOptions"
          multiple
          clearable
          :disabled="readonly"
          :status="methods.join() === selectedMethods(original).join() ? '' : 'warning'"
          @update:value="setMethods(compdoc, $event)"
        />
      </n-form-item-gi>
      <n-form-item-gi span="0:12 700:6" path="mom_no" label="MoM No">
        <n-input
          v-model:value="compdoc.mom_no"
          maxlength="128"
          type="textarea"
          :autosize="{ minRows: 1, maxRows: 3 }"
          :readonly="readonly"
          :status="changed('mom_no')"
        />
      </n-form-item-gi>
      <n-form-item-gi span="12" path="responsible" label="External responsible">
        <n-input
          v-model:value="compdoc.responsible"
          type="textarea"
          placeholder="One person per line or separate with semicolons"
          maxlength="1024"
          show-count
          :autosize="{ minRows: 2, maxRows: 5 }"
          :readonly="readonly"
          :status="changed('responsible')"
        />
      </n-form-item-gi>
      <n-form-item-gi span="12" path="requirements" label="Requirements">
        <n-dynamic-tags v-model:value="compdoc.requirements" :disabled="readonly" />
      </n-form-item-gi>
    </n-grid>
  </n-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { mocOptions } from '@/features/compliance/api/compdocCatalog'
import { selectedMethods, setMethods, unknownMethodsLabel } from '../models/moc'

const props = defineProps<{
  compdoc: ICompDoc
  original: ICompDoc
  readonly: boolean
}>()

const methods = computed(() => selectedMethods(props.compdoc))
const methodOptions = computed(() =>
  mocOptions.map(({ value, label }) => ({
    value,
    label: value === 'M' ? unknownMethodsLabel() : label,
    disabled: methods.value.length > 0 && (value === 'M') !== methods.value.includes('M')
  }))
)

function changed(field: keyof ICompDoc): '' | 'warning' {
  return props.original[field] === props.compdoc[field] ? '' : 'warning'
}
</script>

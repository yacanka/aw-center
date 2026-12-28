import { computed, ref, shallowRef } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import type { FormInst } from 'naive-ui'
import { validateForm } from '@/shared/composables/forms'
import { useDdfController } from './ddfController'
import {
  changedDdfFields,
  commentRows,
  ddfDraft,
  isCommentTable,
  type IDdf
} from '@/features/tools/models/ddf'

type Mode = 'new' | 'view' | 'update'

export function useDdfEditor() {
  const store = useDdfController()
  const original = shallowRef<IDdf>()
  const popupMode = ref<Mode>('view')
  const showModal = ref(false)
  const ddf = ref(ddfDraft())
  const saving = ref(false)
  const converting = ref(false)

  const readOnly = computed(() => popupMode.value === 'view' || saving.value)
  const unsupported = computed(() => !!original.value && !commentRows(original.value.comments))
  const needsConversion = computed(
    () =>
      !!original.value &&
      !unsupported.value &&
      !isCommentTable(original.value.comments) &&
      !converting.value
  )

  function openModal(value: IDdf | undefined, mode: Mode) {
    original.value = mode === 'new' ? undefined : value
    popupMode.value = mode
    ddf.value = ddfDraft(original.value)
    converting.value = false
    showModal.value = true
  }

  async function save(form: FormInst | null) {
    if (readOnly.value) return
    saving.value = true
    try {
      if (!(await validateForm(form))) return
      const record = original.value
      if (!record) {
        if ((await store.createDdf(ddf.value)).ok) showModal.value = false
        return
      }
      const changes = changedDdfFields(record, ddf.value)
      if (converting.value) {
        changes.comments = ddf.value.comments
        changes.comments_revision = record.comments_revision
      }
      if (changes.comments && !changes.comments_revision) {
        window.$message.error(
          errorText(
            'Reload this document before editing comments.',
            'Yorumları düzenlemeden önce belgeyi yeniden yükleyin.'
          )
        )
        return
      }
      if (!Object.keys(changes).length || (await store.updateDdf(record.id, changes)).ok) {
        showModal.value = false
      }
    } finally {
      saving.value = false
    }
  }

  return {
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
  }
}

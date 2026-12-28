import type { FormInst } from 'naive-ui'
import { nextTick } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'

export async function validateForm(formRef: FormInst | null) {
  try {
    if (!formRef) {
      return false
    }
    await formRef.validate()
    return true
  } catch {
    await nextTick()
    const form = (formRef as { $el?: HTMLElement } | null)?.$el
    const field = form?.querySelector<HTMLElement>(
      '.n-form-item-blank--error :is(input:not(:disabled), textarea:not(:disabled), [tabindex="0"]), [aria-invalid="true"]'
    )
    if (field) {
      field.focus()
      field.scrollIntoView?.({ block: 'nearest' })
    } else {
      window.$message.error(
        errorText(
          'Complete all required fields on the form.',
          'Formdaki zorunlu alanları doldurun.'
        )
      )
    }
    return false
  }
}

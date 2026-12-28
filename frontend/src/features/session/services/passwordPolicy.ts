import type { FormItemRule } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'

/** Match the self-service password fields and the login API's input limit. */
export const newPasswordRules: FormItemRule[] = [
  {
    required: true,
    min: 8,
    get message() {
      return errorText('Enter at least 8 characters.', 'En az 8 karakter girin.')
    },
    trigger: 'blur'
  },
  {
    max: 128,
    get message() {
      return errorText('Enter at most 128 characters.', 'En fazla 128 karakter girin.')
    },
    trigger: 'blur'
  }
]

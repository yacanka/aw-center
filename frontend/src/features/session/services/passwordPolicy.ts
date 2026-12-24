import type { FormItemRule } from 'naive-ui'

/** Match the self-service password fields and the login API's input limit. */
export const newPasswordRules: FormItemRule[] = [
  { required: true, min: 8, message: 'Enter at least 8 characters.', trigger: 'blur' },
  { max: 128, message: 'Enter at most 128 characters.', trigger: 'blur' }
]

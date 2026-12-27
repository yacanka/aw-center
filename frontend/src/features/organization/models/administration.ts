export const permissionNames = {
  read: 'Read',
  edit: 'Edit',
  add: 'Add',
  delete: 'Delete',
  integrate: 'Integrate'
}
export type Permission = keyof typeof permissionNames
export const permissions = Object.keys(permissionNames) as Permission[]

export interface Account {
  id: number
  username: string
  name: string
}

export function accountOption(account: Account) {
  return {
    value: account.id,
    label: account.name ? account.name + ' · @' + account.username : '@' + account.username
  }
}

export interface PermissionDirectory {
  users: Account[]
  groups: { id: number; name: string }[]
  grants: {
    user_id: number | null
    group_id: number | null
    permissions: Permission[]
    version: number
  }[]
  automatic: number[]
  inherited: Record<string, Permission[]>
}

export function describePermissions(values: Permission[]) {
  return (
    permissions
      .filter((p) => values.includes(p))
      .map((p) => permissionNames[p])
      .join(', ') || 'None'
  )
}

export interface MailSettings {
  config: {
    to_roles: string[]
    cc_roles: string[]
    normal: { subject: string; body: string }
    overdue: { subject: string; body: string }
  }
  version: number
}

export function previewValues(project: string) {
  return {
    project,
    document_name: 'Flight test report',
    document_no: 'DOC-001',
    document_issue: 'A',
    target_date: '14.04.2027',
    company: 'Example Aviation'
  }
}

export function renderPreview(template: string, values: ReturnType<typeof previewValues>) {
  return template.replace(/\{([a-z_]+)\}/g, (token, field: string) =>
    Object.hasOwn(values, field) ? values[field as keyof typeof values] : token
  )
}

export function validTemplate({ subject, body }: MailSettings['config']['normal']) {
  if (
    !subject.trim() ||
    !body.trim() ||
    subject.length > 255 ||
    body.length > 5000 ||
    /[\r\n\x85\u2028\u2029]/.test(subject)
  )
    return false
  const fields = previewValues('')
  return [subject, body].every((template) => !/[{}]/.test(renderPreview(template, fields)))
}

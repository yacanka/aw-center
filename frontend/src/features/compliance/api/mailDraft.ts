import { compdocDocumentPath } from '@/shared/api/apiPaths'
import { apiClient } from '@/shared/api/http'

export interface MailTarget {
  project: string
  document_id: string
}

export interface MailDraft {
  to: string[]
  cc: string[]
  subject: string
  body: string
  overdue: boolean
  warnings: string[]
}

export async function fetchMailDraft(target: MailTarget, signal: AbortSignal): Promise<MailDraft> {
  const path = compdocDocumentPath(target.project, target.document_id)
  const { data } = await apiClient.get<MailDraft>(path + '/mail-draft/', { signal })
  if (
    !data ||
    ![data.to, data.cc, data.warnings].every(
      (values) => Array.isArray(values) && values.every((value) => typeof value === 'string')
    ) ||
    typeof data.subject !== 'string' ||
    typeof data.body !== 'string' ||
    typeof data.overdue !== 'boolean' ||
    /[\r\n]/.test(data.subject) ||
    [...data.to, ...data.cc].some((value) => /[\r\n,;]/.test(value))
  )
    throw new Error('Invalid mail draft.')
  return data
}

function addresses(values: string[]) {
  return values.map((value) => encodeURIComponent(value).replace('%40', '@')).join(',')
}

/** Avoid handing an oversized URI to clients that would silently truncate the message. */
export function mailDraftLink(draft: MailDraft): string | undefined {
  const cc = draft.cc.length ? 'cc=' + addresses(draft.cc) + '&' : ''
  const subject = encodeURIComponent(draft.subject)
  const body = encodeURIComponent(draft.body.replace(/\r\n?|\n/g, '\r\n'))
  const link = 'mailto:' + addresses(draft.to) + '?' + cc + 'subject=' + subject + '&body=' + body
  return link.length <= 2000 ? link : undefined
}

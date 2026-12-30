import type { ReminderDraft } from '../api/jiraRecords'
import { reminderEmail } from '../models/reminderEmail'

// Same conservative bound as Compliance Docs. Never silently drop a recipient.
export function reminderLink(draft: ReminderDraft) {
  const to = draft.to.map((address) => encodeURIComponent(address).replace('%40', '@')).join(',')
  const link = 'mailto:' + to + '?subject=' + encodeURIComponent(draft.subject)
  return link.length <= 2000 ? link : undefined
}

async function embeddedLogo(signal: AbortSignal): Promise<string> {
  const response = await fetch('/app/icons/pwa-192.png', { signal })
  if (!response.ok) throw new Error('Logo unavailable')
  const png = await response.blob()
  if (png.type !== 'image/png') throw new Error('Invalid logo')
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(png)
  })
}

/** Request the default mail handler only after both clipboard formats have been written. */
export async function openReminder(draft: ReminderDraft, signal: AbortSignal) {
  const href = reminderLink(draft)
  if (!href) return 'Alıcı listesi ve konu Outlook bağlantısına sığmıyor. Taslak açılamadı.'
  let body
  try {
    body = reminderEmail(draft, await embeddedLogo(signal))
  } catch {
    return 'İleti hazırlanamadı. Jira bağlantısını kontrol edip tekrar deneyin.'
  }
  try {
    signal.throwIfAborted()
    await navigator.clipboard.write([
      new ClipboardItem({
        'text/html': new Blob([body.html], { type: 'text/html' }),
        'text/plain': new Blob([body.text], { type: 'text/plain' })
      })
    ])
  } catch {
    return 'İleti panoya kopyalanamadı. Pano iznini ve güvenli bağlantınızı kontrol edip tekrar deneyin.'
  }
  signal.throwIfAborted()
  try {
    const link = document.createElement('a')
    link.href = href
    link.click()
  } catch {
    return 'Outlook açılamadı. Lütfen tekrar deneyin.'
  }
}

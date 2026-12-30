import type { ReminderDraft } from '../api/jiraRecords'
import { formatTurkishDate } from '@/shared/utils/time'

function escapeHtml(value: string) {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

// Classic Outlook uses Word's layout engine. Keep dimensions on tables and text styles inline.
function table(rows: string, width = '100%') {
  return `<table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="${width}"
    style="border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt">${rows}</table>`
}

function row(content: string, padding = '0', background = '') {
  return `<tr><td style="padding:${padding}" ${background ? `bgcolor="${background}"` : ''}>${content}</td></tr>`
}

function paragraph(
  content: string,
  size = 16,
  height = 25,
  color = '#2e465c',
  bold = false,
  align = 'left'
) {
  const style = `font-family:'Segoe UI',Arial,sans-serif;font-size:${size}px;color:${color};font-weight:${bold ? 'bold' : 'normal'}`
  return `<p align="${align}" style="margin:0;text-align:${align};mso-line-height-rule:exactly;line-height:${height}px;${style}"><span style="${style}">${content}</span></p>`
}

function header(logo: string) {
  return `<tr><td align="center" bgcolor="#ffffff" style="padding:9px 0;border-bottom:1px solid #dfe7ef">
    <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" style="margin:0 auto;border-collapse:collapse">
      <tr>
        <td width="28" height="28" valign="middle" style="font-size:1px;line-height:28px;mso-line-height-rule:at-least">
          <img width="28" height="28" alt="" src="${escapeHtml(logo)}" style="display:block;border:0">
        </td>
        <td valign="middle" style="padding-left:7px;white-space:nowrap">${paragraph('AW Center', 17, 23, '#102c46', true)}</td>
      </tr>
    </table>
  </td></tr>`
}

function footerRow(text: string) {
  // Outlook's Merge Formatting drops paragraph alignment but keeps centered tables.
  const note = table(row(paragraph(text, 12, 18, '#52687c', false, 'center')), '324')
  return `<tr><td align="center" bgcolor="#f7f9fc" style="padding:14px 40px;text-align:center">
    ${note}
  </td></tr>`
}

function issueCard(draft: ReminderDraft, date: string, url: string) {
  // Let technical identifiers wrap at underscores before splitting a word.
  const title = escapeHtml(draft.title).replaceAll('_', '_<wbr>')
  const cellStyle = 'padding:12px 0 0;border-top:1px solid #d1dfec'
  const field = (label: string, value: string) =>
    `<td width="37%" style="${cellStyle}">
      ${paragraph(label, 13, 19, '#4d6479')}
      ${paragraph(escapeHtml(value), 17, 23, '#102c46', true)}
    </td>`
  const fields = table(
    `<tr>
      ${field('CCB toplantısı', 'CCB ' + draft.ccb_no)}
      ${field('Son kapatma tarihi', date)}
      <td width="26%" align="right" valign="bottom" style="${cellStyle}">${jiraButton(url)}</td>
    </tr>`
  )
  const details = table(
    row(paragraph(escapeHtml(draft.issue), 14, 20, '#095fb7', true)) +
      `<tr><td style="padding:4px 0 15px;word-wrap:break-word;overflow-wrap:anywhere">
        ${paragraph(title, 19, 26, '#102c46', true)}
      </td></tr>` +
      row(fields)
  )
  return table(
    `<tr><td bgcolor="#f1f6fb" style="padding:17px 22px 18px;border-left:4px solid #076ad3">${details}</td></tr>`
  )
}

function jiraButton(url: string) {
  // Outlook can split a block link at the arrow when pasting with source formatting.
  const link = `<a href="${escapeHtml(url)}" style="color:#0755a7;text-decoration:none;font-weight:bold;white-space:nowrap">Jira’da aç&nbsp;<span aria-hidden="true" style="font-size:18px">›</span></a>`
  return `<table role="presentation" align="right" width="112" cellpadding="0" cellspacing="0" border="0">
    <tr><td align="center" bgcolor="#ffffff" style="border:1px solid #bad4f1;border-radius:5px;padding:7px 12px">${paragraph(link, 14, 20, '#0755a7', true, 'center')}</td></tr>
  </table>`
}

/** Clipboard fragments only. The user's signature belongs to Outlook. */
export function reminderEmail(draft: ReminderDraft, logo: string) {
  const url = new URL(draft.jira_url ?? '')
  if (
    !['https:', 'http:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    !url.pathname.endsWith('/browse/' + encodeURIComponent(draft.issue))
  )
    throw new Error('Invalid Jira link')
  const date = formatTurkishDate(draft.due_date)
  const heading = 'Açık görev hatırlatması'
  const request = `Lütfen aşağıdaki Jira kaydında size atanmış tüm açık alt görevleri ${date} tarihine kadar tamamlayıp Jira’da kapatın.`
  const footer = 'Bu ileti AW Center · Jira Watcher ile hazırlandı.'
  const body = table(
    row(paragraph(heading, 24, 32, '#102c46', true), '0 0 16px') +
      row(paragraph('Merhaba,'), '0 0 10px') +
      row(paragraph(request.replace(date, `<strong>${date}</strong>`)), '0 0 23px') +
      row(issueCard(draft, date, url.href)) +
      row(paragraph('Teşekkürler.'), '22px 0 0')
  )
  const card = table(
    header(logo) + row(body, '24px 40px 30px', '#ffffff') + footerRow(footer),
    '632'
  )
  const html = table(row(card, '24px 0', '#ecf1f6'))
  const text = [
    heading,
    '',
    'Merhaba,',
    request,
    '',
    draft.issue + ' · ' + draft.title,
    'CCB ' + draft.ccb_no + ' · Son kapatma tarihi ' + date,
    url.href,
    '',
    'Teşekkürler.',
    footer
  ].join('\r\n')
  return { html, text }
}

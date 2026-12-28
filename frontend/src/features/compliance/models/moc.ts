import type { ICompDoc } from './compdocs'
import { errorText } from '@/shared/api/errorLanguage'

type Methods = Pick<ICompDoc, 'moc' | 'moc_values'>

/** A legacy M records multiple methods without identifying them. */
export function selectedMethods(document: Methods): string[] {
  if (document.moc_values?.length) return document.moc_values
  return document.moc ? [document.moc] : []
}

export function unknownMethodsLabel() {
  return errorText('M · Details unknown', 'M · Ayrıntılar bilinmiyor')
}

export function methodLabel(document: Methods): string {
  const values = selectedMethods(document)
  return values[0] === 'M' ? unknownMethodsLabel() : values.join(', ') || '—'
}

/** Keep M exclusive and synchronize the one-character numbering keyword. */
export function setMethods(document: Methods, selection: string[] | null) {
  const values = [...new Set(selection)].sort()
  if (values.includes('M') && values.length > 1) return
  document.moc = values.length > 1 ? 'M' : (values[0] ?? null)
  document.moc_values = values.filter((value) => value !== 'M')
}

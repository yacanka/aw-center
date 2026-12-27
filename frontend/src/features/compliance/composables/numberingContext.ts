import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { fetchNumberingFormat, type NumberingContextField } from '../api/compdocNumbering'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import type { ICompDoc } from '../models/compdocs'
import { resolvedChapters } from '../models/documentPanels'

type NumberingDocument = Pick<ICompDoc, 'ata' | 'moc'> & { needsAtaChoice?: boolean }

export function numberingDocument(document: ICompDoc, selected: string | null): NumberingDocument {
  const chapters = resolvedChapters(document)
  const chosen = selected && chapters.includes(selected) ? selected : null
  return {
    ata: chapters.length === 1 ? chapters[0] : chosen,
    moc: document.moc,
    needsAtaChoice: chapters.length > 1 && !chosen
  }
}

export function isDocumentKeyword(key: string): key is 'ata' | 'moc' {
  return key === 'ata' || key === 'moc'
}

function documentKeywordValue(document: NumberingDocument, key: 'ata' | 'moc'): string {
  const value = document[key] ?? ''
  return key === 'ata' ? value.replaceAll('-', '') : value
}

export function documentNumberingContext(
  values: Record<string, string>,
  document: NumberingDocument
) {
  return Object.fromEntries(
    Object.entries(values).map(([key, value]) => [
      key,
      isDocumentKeyword(key) ? documentKeywordValue(document, key) : value
    ])
  )
}

/** Load fields for the selected format, discarding stale replies after selection changes. */
export function useNumberingContext(
  project: Ref<string>,
  format: Ref<string | null>,
  enabled: Ref<boolean>,
  savedValues?: Ref<Record<string, string | number | boolean> | undefined>,
  documents?: Ref<NumberingDocument[]>
) {
  const fields = ref<NumberingContextField[]>([])
  const values = ref<Record<string, string>>({})
  const displayValues = computed(() => {
    const selected = documents?.value
    if (!selected?.length) return values.value
    const common = documentNumberingContext(values.value, selected[0])
    for (const key of ['ata', 'moc'] as const) {
      if (
        Object.hasOwn(common, key) &&
        selected.some((document) => documentKeywordValue(document, key) !== common[key])
      )
        common[key] = ''
    }
    return common
  })
  const loading = ref(false)
  const loaded = ref(false)
  const error = ref<ErrorFeedback>('')
  let controller: AbortController | undefined
  const valid = computed(
    () =>
      loaded.value &&
      !loading.value &&
      !error.value &&
      fields.value.every((field) => {
        if (documents && isDocumentKeyword(field.key)) {
          const key = field.key
          return documents.value.every((document) => {
            if (key === 'ata' && document.needsAtaChoice) return false
            const value = documentKeywordValue(document, key)
            return (
              (!field.required || Boolean(value.trim())) && [...value].length <= field.max_length
            )
          })
        }
        const value = values.value[field.key] || ''
        return (!field.required || Boolean(value.trim())) && [...value].length <= field.max_length
      })
  )
  const payload = computed(() =>
    Object.fromEntries(
      fields.value
        .filter((field) => isDocumentKeyword(field.key) || displayValues.value[field.key]?.trim())
        .map((field) => [field.key, displayValues.value[field.key] || ''])
    )
  )

  async function load() {
    controller?.abort()
    const current = new AbortController()
    controller = current
    fields.value = []
    values.value = {}
    error.value = ''
    loaded.value = false
    loading.value = false
    if (!enabled.value || !format.value) return
    loading.value = true
    try {
      const contract = await fetchNumberingFormat(project.value, format.value, current.signal)
      if (current.signal.aborted) return
      fields.value = contract.fields
      values.value = Object.fromEntries(
        contract.fields.map((field) => [
          field.key,
          savedValues?.value && Object.hasOwn(savedValues.value, field.key)
            ? String(savedValues.value[field.key])
            : ''
        ])
      )
      loaded.value = true
    } catch (cause) {
      if (!current.signal.aborted) error.value = formatApiErrorFeedback(cause)
    } finally {
      if (!current.signal.aborted) loading.value = false
    }
  }
  watch([project, format, enabled], () => void load(), { immediate: true })
  onBeforeUnmount(() => controller?.abort())
  return { fields, values, displayValues, loading, loaded, error, valid, payload, load }
}

import type { IColumnSetting, ICompDocFieldMetadata } from '@/features/compliance/models/compdocs'

const STORAGE_PREFIX = 'compdocs>column_settings'
const MINIMUM_WIDTH = 60
const MAXIMUM_WIDTH = 600
const RENAMED_DOCUMENT_COLUMNS = new Map([
  ['name', 'document_name'],
  ['number', 'document_no'],
  ['issue', 'document_issue']
])

interface StoredColumnSettings {
  schema_version: number
  project: string
  settings: unknown
}

/** Return schema-compatible saved settings for one project. */
export function readCompdocColumnSettings(
  project: string,
  fields: ICompDocFieldMetadata[],
  schemaVersion: number
): IColumnSetting[] {
  const raw = localStorage.getItem(storageKey(project))
  if (!raw) return createDefaultColumnSettings(fields)
  try {
    const stored = JSON.parse(raw) as StoredColumnSettings
    if (stored.project !== project) throw new Error('Column project mismatch')
    if (stored.schema_version === 4 && schemaVersion === 5) {
      const renamed = validSettings(stored.settings)
        .filter((setting) => setting.key !== 'path')
        .map((setting) => ({
          ...setting,
          key: RENAMED_DOCUMENT_COLUMNS.get(setting.key) ?? setting.key
        }))
      const migrated = reconcileColumnSettings(renamed, fields)
      saveCompdocColumnSettings(project, schemaVersion, migrated)
      return migrated
    }
    if (stored.schema_version !== schemaVersion) throw new Error('Column schema mismatch')
    return reconcileColumnSettings(stored.settings, fields)
  } catch {
    localStorage.removeItem(storageKey(project))
    return createDefaultColumnSettings(fields)
  }
}

/** Persist validated settings with their server schema identity. */
export function saveCompdocColumnSettings(
  project: string,
  schemaVersion: number,
  settings: IColumnSetting[]
) {
  localStorage.setItem(
    storageKey(project),
    JSON.stringify({ schema_version: schemaVersion, project, settings })
  )
}

/** Remove only the active project's table preferences. */
export function clearCompdocColumnSettings(project: string) {
  localStorage.removeItem(storageKey(project))
}

const registerWidths = new Map([
  ['document_name', 322],
  ['document_no', 160],
  ['panel', 150],
  ['ata', 110],
  // Keep both DocProof and Teamcenter comparisons readable alongside the issue.
  ['document_issue', 160],
  ['status', 196],
  ['target_date', 156]
])

/** Prioritize the register fields, filling gaps in smaller schemas with available defaults. */
export function createDefaultColumnSettings(fields: ICompDocFieldMetadata[]) {
  const available = fields.filter((field) => field.default_visible)
  const order = [
    ...registerWidths.keys(),
    ...available.filter((field) => !registerWidths.has(field.key)).map((field) => field.key)
  ]
  const settings = order
    .flatMap((key) => {
      const field = available.find((item) => item.key === key)
      return field
        ? [{ ...createSetting(field), width: registerWidths.get(key) ?? field.width }]
        : []
    })
    .slice(0, registerWidths.size)
  return settings.map((item) =>
    item.key === 'document_no' && settings[0].key === 'document_name'
      ? { ...item, underName: true }
      : item
  )
}

/** Create a layout containing every server field. */
export function createAllColumnSettings(fields: ICompDocFieldMetadata[]) {
  return fields.map(createSetting)
}

/** Drop stale/duplicate keys and apply current server capabilities. */
export function reconcileColumnSettings(settings: unknown, fields: ICompDocFieldMetadata[]) {
  const fieldsByKey = new Map(fields.map((field) => [field.key, field]))
  const seen = new Set<string>()
  const saved = validSettings(settings)
  const reconciled = saved.flatMap((setting) => {
    const field = fieldsByKey.get(setting.key)
    if (!field || seen.has(setting.key)) return []
    seen.add(setting.key)
    const column: IColumnSetting = sanitizeSetting(setting, field)
    if (
      column.key === 'document_no' &&
      setting.underName === true &&
      fieldsByKey.has('document_name') &&
      saved.some((item) => item.key === 'document_name')
    )
      column.underName = true
    return [column]
  })
  // A missing field may have been deliberately hidden by the user.
  return reconciled.length ? reconciled : createDefaultColumnSettings(fields)
}

function createSetting(field: ICompDocFieldMetadata): IColumnSetting {
  return {
    key: field.key,
    width: field.width,
    sorter: field.sortable,
    filter: field.filter_kind !== 'none',
    ellipsis: field.ellipsis
  }
}

function sanitizeSetting(setting: IColumnSetting, field: ICompDocFieldMetadata): IColumnSetting {
  const width = Number(setting.width)
  return {
    key: field.key,
    width: Math.min(
      MAXIMUM_WIDTH,
      Math.max(MINIMUM_WIDTH, Number.isFinite(width) ? width : field.width)
    ),
    sorter: Boolean(setting.sorter && field.sortable),
    filter: Boolean(setting.filter && field.filter_kind !== 'none'),
    ellipsis: Boolean(setting.ellipsis)
  }
}

function validSettings(value: unknown): IColumnSetting[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is IColumnSetting => {
    if (!item || typeof item !== 'object') return false
    return typeof (item as Partial<IColumnSetting>).key === 'string'
  })
}

function storageKey(project: string) {
  return `${STORAGE_PREFIX}>${project}`
}

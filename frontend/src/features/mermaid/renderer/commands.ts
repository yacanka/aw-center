import { THEMES, type DiagramTheme } from '../models/project'

export type ViewAction = 'fit' | 'in' | 'out' | 'actual'
export type ExportCommand = {
  type: 'export'
  revision: number
  requestId: string
  format: 'svg' | 'png'
  factor: 1 | 2 | 3
  transparent: boolean
}
export type RendererCommand =
  | { type: 'render'; revision: number; code: string; theme: DiagramTheme }
  | { type: 'invalidate'; revision: number; clear: boolean }
  | { type: 'view'; action: ViewAction }
  | ExportCommand

/** Only accept commands from the embedding window for this renderer instance. */
export function readCommand(
  event: Pick<MessageEvent, 'source' | 'origin' | 'data'>,
  parentWindow: Window,
  parentOrigin: string,
  channel: string,
  currentRevision: number
): RendererCommand | null {
  if (
    event.source !== parentWindow ||
    event.origin !== parentOrigin ||
    event.data?.channel !== channel
  )
    return null
  const data = event.data
  if (data.type === 'view')
    return ['fit', 'in', 'out', 'actual'].includes(data.action) ? data : null
  if (!Number.isSafeInteger(data.revision)) return null
  // The export handler replies to stale requests with the original request ID.
  if (data.type === 'export')
    return typeof data.requestId === 'string' &&
      ['svg', 'png'].includes(data.format) &&
      [1, 2, 3].includes(data.factor) &&
      typeof data.transparent === 'boolean'
      ? data
      : null
  if (data.revision < currentRevision) return null
  if (data.type === 'invalidate')
    return { type: 'invalidate', revision: data.revision, clear: Boolean(data.clear) }
  if (data.type === 'render' && typeof data.code === 'string' && THEMES.includes(data.theme))
    return data
  return null
}

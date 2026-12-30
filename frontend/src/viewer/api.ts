import {
  parseCompdocDashboard,
  parseDashboardRiskPage,
  parsePresentation
} from '@/features/compliance/models/parseCompdocDashboard'
import { RequestError } from '@/shared/api/apiError'
import type { DashboardRiskLoader } from '@/features/compliance/models/compdocDashboard'
import type { CertificationProject } from '@/features/compliance/models/certificationProjects'
import type { DashboardSettingsStore } from '@/features/compliance/composables/dashboardSettings'

export interface ViewerSource {
  projects: (CertificationProject & { office: boolean })[]
  source_kind: 'local' | 'backup'
  read_at: string
  warning: string
}

// The desktop interface is Turkish. Never interpolate server text or local database paths.
function sourceProblem(detail: unknown): string {
  switch (detail) {
    case 'Ağ yedeğine erişilemiyor.':
      return 'Ağ yedeğine erişilemiyor. Bağlantıyı kontrol edip kaynağı yenileyin.'
    case 'Dosyayı okumak için Windows erişim izni gerekiyor.':
      return 'Windows okuma iznini kontrol edin veya masaüstü uygulamasından başka bir kaynak seçin.'
    case 'Veritabanı bulunamadı.':
      return 'Veritabanı bulunamadı. Masaüstü uygulamasından geçerli bir kaynak seçin.'
    default:
      return 'Veriler güncellenemedi. Kaynağı yenileyin veya masaüstü uygulamasından başka bir dosya seçin.'
  }
}

export interface ViewerDocument {
  id: string
  document_name: string
  document_no: string | null
  company: string
  status: string
  panel: string
  panel_id: string
  panel_memberships: Array<{ id: string; panel: string; atas: string[] }>
  unassigned_atas: string[]
  ata: string
  cat: string | null
  trimmed_cat: string
  risk_level: string
  quality_issues: string[]
  delivery_bucket: string
  moc: string | null
  document_issue: string | null
  cover_page_no: string | null
  cover_page_issue: string | null
  target_date: string | null
  revised_target_date: string | null
  release_date: string | null
}

async function request(
  path: string,
  method: 'GET' | 'POST',
  signal?: AbortSignal,
  accept = 'application/json',
  body?: string
) {
  const session = document.querySelector<HTMLMetaElement>('meta[name="dashboard-session"]')?.content
  if (!session || session === '__DASHBOARD_SESSION__')
    throw new RequestError('Görüntüleyiciyi masaüstü uygulamasından açın.')
  const response = await fetch(path, {
    method,
    headers: {
      'X-Dashboard-Session': session,
      Accept: accept,
      ...(body ? { 'Content-Type': 'application/json' } : {})
    },
    body,
    redirect: 'error',
    credentials: 'same-origin',
    cache: 'no-store',
    signal
  }).catch((error: unknown) => {
    if (signal?.aborted || !(error instanceof TypeError)) throw error
    throw new RequestError(
      'Masaüstü görüntüleyicisine bağlanılamadı. Uygulamanın açık olduğunu kontrol edip panoyu yeniden açın.'
    )
  })
  if (!response.ok) {
    if (response.status === 403)
      throw new RequestError('Oturumu masaüstü uygulamasından yeniden açın.')
    if (response.status === 404 && accept === 'application/pdf') {
      throw new RequestError(
        'Seçili projenin tip sertifikası bulunamadı. Veri kaynağını yenileyin ve sertifikanın projeye eklendiğini kontrol edin.'
      )
    }
    if (response.status === 409) {
      const problem = await response.json().catch(() => null)
      throw new RequestError(sourceProblem(problem?.detail))
    }
    if (method === 'POST' && path !== '/viewer/refresh') {
      throw new RequestError(
        'Görüntüleyici ayarı kaydedilemedi. Masaüstü uygulamasını yeniden açıp ayarı kontrol edin.'
      )
    }
    if (response.status === 404)
      throw new RequestError(
        'Seçili kayıt bu veri kaynağında bulunamadı. Proje listesini yenileyin.'
      )
    throw new RequestError(
      'Görüntüleyici seçili veri kaynağını okuyamadı. Masaüstü uygulamasında kaynak dosyasının erişilebilir olduğunu kontrol edin.'
    )
  }
  return response
}

async function read(path: string, method: 'GET' | 'POST', signal: AbortSignal) {
  const response = await request(path, method, signal)
  try {
    return await response.json()
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error
    throw new RequestError(
      'Görüntüleyiciden eksik veya geçersiz veri geldi. Masaüstü uygulamasından kaynağı yenileyin.'
    )
  }
}

export type ViewerTheme = 'light' | 'dark' | 'system'

export async function readViewerTheme(signal: AbortSignal): Promise<ViewerTheme> {
  const { theme } = await read('/viewer/theme', 'GET', signal)
  if (theme !== 'light' && theme !== 'dark' && theme !== 'system')
    throw new RequestError('Geçersiz tema.')
  return theme
}

export async function saveViewerTheme(theme: ViewerTheme) {
  await request('/viewer/theme', 'POST', undefined, 'application/json', JSON.stringify({ theme }))
}

const settingsPath = (project: string) => `/viewer/projects/${encodeURIComponent(project)}/settings`

export const viewerDashboardSettings: DashboardSettingsStore = {
  async read(project, signal) {
    const result = await read(settingsPath(project), 'GET', signal)
    if (typeof result?.show_slice_labels !== 'boolean')
      throw new RequestError('Geçersiz dashboard ayarı.')
    return result
  },
  async save(project, settings) {
    await request(
      settingsPath(project),
      'POST',
      undefined,
      'application/json',
      JSON.stringify(settings)
    )
  }
}

export async function readArtwork(project: string, signal: AbortSignal): Promise<Blob> {
  const response = await request(
    '/viewer/projects/' + encodeURIComponent(project) + '/artwork',
    'GET',
    signal,
    'image/webp'
  )
  return response.blob()
}

export async function readTcCertificate(project: string, signal: AbortSignal): Promise<Blob> {
  const response = await request(
    `/viewer/projects/${encodeURIComponent(project)}/tc-certificate`,
    'GET',
    signal,
    'application/pdf'
  )
  return response.blob()
}

export async function readSource(signal: AbortSignal, refresh = false): Promise<ViewerSource> {
  const result = refresh
    ? await read('/viewer/refresh', 'POST', signal)
    : await read('/viewer/projects', 'GET', signal)
  if (!Array.isArray(result?.projects))
    throw new RequestError('Masaüstü uygulamasından bir veri kaynağı seçin.')
  return { ...result, warning: result.warning ? sourceProblem(result.warning) : '' }
}

export async function readDashboard(project: string, signal: AbortSignal) {
  return parseCompdocDashboard(
    await read(`/viewer/projects/${encodeURIComponent(project)}/dashboard`, 'GET', signal)
  )
}

export async function readPresentation(project: string, signal: AbortSignal) {
  return parsePresentation(
    await read(`/viewer/projects/${encodeURIComponent(project)}/presentation`, 'GET', signal),
    project
  )
}

export const readDashboardRisks: DashboardRiskLoader = async (project, query, signal) => {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value))
  }
  return parseDashboardRiskPage(
    await read(`/viewer/projects/${encodeURIComponent(project)}/risks?${params}`, 'GET', signal)
  )
}

export async function readDocuments(
  project: string,
  signal: AbortSignal
): Promise<ViewerDocument[]> {
  return read(`/viewer/projects/${encodeURIComponent(project)}/documents`, 'GET', signal)
}

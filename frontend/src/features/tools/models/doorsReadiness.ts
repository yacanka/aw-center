import type { DoorsStatus } from '@/features/integrations/api/doorsAutomation'
import { errorText } from '@/shared/api/errorLanguage'

/** A worker heartbeat confirms availability only. A DOORS client may still require sign-in. */
export function doorsReadiness(worker: DoorsStatus | null) {
  if (!worker)
    return errorText(
      'Refresh the worker status to check availability.',
      'Kullanılabilirliği kontrol etmek için işçi durumunu yenileyin.'
    )
  if (worker.available)
    return errorText('The Windows worker is available.', 'Windows işçisi kullanılabilir.')
  if (!worker.configured)
    return errorText(
      'Ask an administrator to configure the Windows worker for DOORS, then refresh its status.',
      'Yöneticinizden Windows işçisini DOORS için yapılandırmasını isteyin. Ardından durumu yenileyin.'
    )
  return errorText(
    'The worker is offline. Ask its operator to start the worker, open DOORS and sign in to the correct database.',
    'İşçi çevrimdışı. Sorumlu kişiden işçiyi başlatmasını, DOORS’u açmasını ve doğru veritabanında oturum açmasını isteyin.'
  )
}

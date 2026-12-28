import { h, inject, provide, ref, watch, type InjectionKey, type Ref } from 'vue'
import { NButton, type NotificationReactive } from 'naive-ui'
import { useRouter } from 'vue-router'
import { errorText } from '@/shared/api/errorLanguage'
import { fetchJobChanges, type JobChange } from '../api/jobChanges'

const changeVersion: InjectionKey<Ref<number>> = Symbol('jobChanges')
const overlap = 16
const interval = 12000

export function useJobAttentionVersion() {
  return inject(changeVersion, null)
}

function visibleJob(id: string) {
  return Array.from(document.querySelectorAll<HTMLElement>('[data-attention-job]')).some(
    (element) => {
      if (element.dataset.attentionJob !== id || element.closest('[hidden],[aria-hidden="true"]'))
        return false
      const rect = element.getBoundingClientRect()
      return (
        rect.height > 0 &&
        rect.width > 0 &&
        rect.top < window.innerHeight &&
        rect.bottom > 0 &&
        rect.left < window.innerWidth &&
        rect.right > 0 &&
        getComputedStyle(element).visibility !== 'hidden'
      )
    }
  )
}

/** Keep only transient event positions in sibling tabs. No job content is persisted. */
export function watchJobChanges(account: number, changed: (items: JobChange[]) => void) {
  const started = performance.now()
  let baseline: number | undefined
  const consumed = new Set<number>()
  let cursor = 0
  let disposed = false
  let timer: ReturnType<typeof setTimeout> | undefined
  let read: AbortController | undefined
  let channel: BroadcastChannel | undefined
  let backoff = interval
  const active = () => !disposed && document.visibilityState === 'visible' && document.hasFocus()

  function advance(position: number, ids: number[]) {
    cursor = Math.max(cursor, position)
    ids.forEach((id) => consumed.add(id))
    for (const id of consumed) if (id <= cursor - overlap) consumed.delete(id)
  }

  function share() {
    if (baseline !== undefined) channel?.postMessage({ baseline, cursor, seen: [...consumed] })
  }

  // A listening tab can take over after focus moves, even if no active job was seen.
  try {
    channel = new BroadcastChannel('aw-job-events:' + account)
    channel.onmessage = ({ data }) => {
      if (disposed) return
      if (data === null) {
        share()
        return
      }
      if (
        Number.isSafeInteger(data?.baseline) &&
        data.baseline >= 0 &&
        Number.isSafeInteger(data.cursor) &&
        data.cursor >= data.baseline &&
        Array.isArray(data.seen) &&
        data.seen.length <= overlap &&
        data.seen.every(Number.isSafeInteger)
      ) {
        baseline ??= data.baseline
        advance(data.cursor, data.seen)
      }
    }
    channel.postMessage(null)
  } catch {
    // Restricted browsers still poll in the focused tab and have full job history.
    channel = undefined
  }

  async function poll() {
    if (read || !active()) return
    clearTimeout(timer)
    const request = new AbortController()
    read = request
    let delay = interval
    try {
      const params =
        baseline === undefined
          ? { elapsed_ms: Math.ceil(performance.now() - started) }
          : { after: Math.max(baseline, cursor - overlap) }
      const result = await fetchJobChanges(params, request.signal)
      if (request.signal.aborted || !active()) return
      if (result.account !== account) {
        stop()
        return
      }
      if ('elapsed_ms' in params && baseline !== undefined) {
        // An existing tab supplied the session position during this initial read.
        delay = 0
        return
      }
      baseline ??= result.baseline
      const fresh = result.items.filter(
        (item) => item.event_id > cursor - overlap && !consumed.has(item.event_id)
      )
      if (fresh.length) {
        const unique = new Map(fresh.map((item) => [item.job_id, item]))
        changed([...unique.values()].filter((item) => !visibleJob(item.job_id)))
      }
      advance(
        result.cursor,
        result.items.map((item) => item.event_id)
      )
      share()
      backoff = interval
      if (result.more) delay = 500
    } catch {
      // A polling outage says nothing about the result. Resume at the last good cursor.
      delay = backoff = Math.min(backoff * 2, 60000)
    } finally {
      if (read === request) {
        read = undefined
        if (active()) timer = setTimeout(poll, delay)
      }
    }
  }

  function pause() {
    clearTimeout(timer)
    read?.abort()
    read = undefined
  }

  function resume() {
    if (active()) void poll()
    else pause()
  }

  function stop() {
    disposed = true
    pause()
    channel?.close()
    document.removeEventListener('visibilitychange', resume)
    window.removeEventListener('focus', resume)
    window.removeEventListener('online', resume)
    window.removeEventListener('blur', pause)
  }

  document.addEventListener('visibilitychange', resume)
  window.addEventListener('focus', resume)
  window.addEventListener('online', resume)
  window.addEventListener('blur', pause)
  resume()
  return stop
}

export function provideJobAttention(account: () => number | undefined) {
  const version = ref(0)
  provide(changeVersion, version)
  const router = useRouter()
  watch(
    account,
    (id, _, cleanup) => {
      if (!id) return
      let notice: NotificationReactive | undefined
      let count = 0
      const stop = watchJobChanges(id, (items) => {
        version.value++
        if (!items.length) return
        count += items.length
        const single = count === 1 ? items[0] : undefined
        notice?.destroy()
        const current: NotificationReactive = window.$notification.warning({
          title: single
            ? errorText('A job needs attention', 'Bir iş müdahale bekliyor')
            : errorText('Jobs need attention', 'Müdahale bekleyen işler var'),
          content:
            single?.status === 'reconciliation_required'
              ? errorText(
                  'Check the result before sending another change.',
                  'Yeniden göndermeden önce sonucu kontrol edin.'
                )
              : errorText(
                  'Review the next step in Job Center.',
                  'Sonraki adımı İşlemlerim ekranında inceleyin.'
                ),
          duration: 7000,
          keepAliveOnHover: true,
          action: () =>
            h(
              NButton,
              {
                text: true,
                type: 'primary',
                onClick: () => {
                  if (id !== account() || current !== notice) return
                  void router.push({
                    name: 'jobs',
                    query: single ? { job: single.job_id } : { status: 'attention' }
                  })
                  current.destroy()
                }
              },
              () =>
                single ? errorText('Open job', 'İşi aç') : errorText('Review jobs', 'İşleri incele')
            ),
          onAfterLeave: () => {
            if (notice === current) {
              count = 0
              notice = undefined
            }
          }
        })
        notice = current
      })
      cleanup(() => {
        stop()
        notice?.destroy()
        notice = undefined
      })
    },
    { immediate: true, flush: 'sync' }
  )
}

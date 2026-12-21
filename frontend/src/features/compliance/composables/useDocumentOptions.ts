import { inject, provide, shallowRef, watch, type InjectionKey } from 'vue'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { fetchCompdocOptions, type CompdocReferenceOption } from '../api/compdocOptions'

interface OptionsScope {
  project: string
  show: boolean
  canEdit: boolean
}
type Kind = 'user' | 'group'
const key: InjectionKey<ReturnType<typeof createDocumentOptions>> = Symbol('documentOptions')

function createDocumentOptions(
  props: OptionsScope,
  userId: () => number | undefined = () => undefined
) {
  const scope = useLatestRequest()
  const users = shallowRef<CompdocReferenceOption[]>([])
  const groups = shallowRef<CompdocReferenceOption[]>([])
  const requests = new Map<Kind, Promise<void>>()

  watch(
    [() => props.project, () => props.show, () => props.canEdit, userId],
    () => {
      scope.invalidate()
      requests.clear()
      users.value = []
      groups.value = []
    },
    { flush: 'sync' }
  )

  function load(kind: Kind) {
    if (!props.canEdit || !props.show || !props.project || scope.isDisposed()) return
    const cached = requests.get(kind)
    if (cached) return cached
    const isCurrent = scope.capture()
    const target = kind === 'user' ? users : groups
    const request = fetchCompdocOptions(props.project, kind)
      .then((options) => {
        if (isCurrent()) target.value = options
      })
      .catch((error) => {
        if (!isCurrent()) return
        requests.delete(kind)
        throw error
      })
    requests.set(kind, request)
    return request
  }

  return { users, groups, load }
}

/** Reuse in-flight and successful reads only within this open, authorized workspace. */
export function provideDocumentOptions(props: OptionsScope, userId: () => number | undefined) {
  provide(key, createDocumentOptions(props, userId))
}

export function useDocumentOptions(props: OptionsScope) {
  return inject(key, () => createDocumentOptions(props), true)
}

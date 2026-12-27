import {
  getCurrentScope,
  hasInjectionContext,
  inject,
  onScopeDispose,
  provide,
  shallowRef,
  type InjectionKey
} from 'vue'
import type { PersonalProvider } from '../api/personalConnection'
import { getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'

type Provider = PersonalProvider | 'jira'
interface ConnectionOptions {
  warning?: ErrorFeedback
  savedTokenInvalid?: boolean
}
export type Connect = (provider: Provider, options?: ConnectionOptions) => Promise<boolean>
export interface ConnectionRequest extends ConnectionOptions {
  provider: Provider
  result: Promise<boolean>
  finish: (connected: boolean) => void
}
const key: InjectionKey<Connect> = Symbol('connection-prompt')

/** Only share the credential dialog. Each caller decides whether its operation can safely resume. */
export function provideConnectionPrompt() {
  const pending = shallowRef<ConnectionRequest>()
  const connect: Connect = (provider, options) => {
    const current = pending.value
    if (current) return current.provider === provider ? current.result : Promise.resolve(false)
    let resolve!: (success: boolean) => void
    const result = new Promise<boolean>((done) => {
      resolve = done
    })
    pending.value = {
      provider,
      ...options,
      result,
      finish(connected) {
        if (pending.value?.result !== result) return
        pending.value = undefined
        resolve(connected)
      }
    }
    return result
  }
  const cancel = () => pending.value?.finish(false)
  provide(key, connect)
  onScopeDispose(cancel)
  return { pending, cancel }
}

const unavailable: Connect = async () => false
export function useConnectionPrompt(): Connect {
  if (!hasInjectionContext()) return unavailable
  const connect = inject(key, unavailable)
  if (!getCurrentScope()) return connect
  let disposed = false
  onScopeDispose(() => {
    disposed = true
  })
  return (provider, options) => (disposed ? Promise.resolve(false) : connect(provider, options))
}

/** Use only for read operations. Never replay an action that may have committed a change. */
export async function readWithConnection<T>(
  read: () => Promise<T>,
  reconnect: (error: unknown) => Promise<boolean>,
  current: () => boolean
): Promise<T> {
  try {
    return await read()
  } catch (error) {
    if (current() && (await reconnect(error)) && current()) return read()
    throw error
  }
}

export function useTeamcenterConnection() {
  const connect = useConnectionPrompt()
  let disposed = false
  onScopeDispose(() => {
    disposed = true
  })
  const reconnect = async (error: unknown) =>
    !disposed &&
    ['TEAMCENTER_AUTH_FAILED', 'INTEGRATION_CONNECTION_REQUIRED'].includes(
      getApiErrorCode(error) || ''
    ) &&
    connect('teamcenter')
  const read = <T>(operation: () => Promise<T>) =>
    readWithConnection(operation, reconnect, () => !disposed)
  return { read, reconnect }
}

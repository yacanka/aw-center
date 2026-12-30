import { defineStore } from 'pinia'
import { isAxiosError } from 'axios'
import type { IPermission, IPreferences, IUser, UserProfile } from '@/features/session/models/auth'
import { hasEffectivePermission } from '@/features/session/services/accessPolicy'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { notifyError, notifySuccess } from '@/shared/services/notify'
import {
  changeSessionPassword,
  confirmPasswordReset,
  createSession,
  deleteSession,
  fetchSession,
  requestPasswordReset,
  updateSessionPreferences,
  updateSessionProfile,
  type LoginCredentials
} from '@/features/session/api/sessionApi'
import { resetSessionScopedStores } from '@/features/session/stores/sessionScope'
import { cancelSessionScopedRequests, isAuthenticationFailure } from '@/shared/api/http'

export type SessionStatus = 'unknown' | 'authenticated' | 'anonymous' | 'unavailable'

function responseMayBeLost(error: unknown) {
  return (
    isAxiosError(error) &&
    error.code !== 'ERR_CANCELED' &&
    (!error.response || [502, 503, 504].includes(error.response.status))
  )
}

/** A read may confirm a lost write. A different account or an unavailable read cannot. */
async function checkSessionAfterWrite(error: unknown) {
  if (!responseMayBeLost(error)) throw error
  try {
    return await fetchSession()
  } catch {
    throw error
  }
}

export const useSessionStore = defineStore('session', {
  state: () => ({
    status: 'unknown' as SessionStatus,
    user: null as IUser | null,
    loading: false
  }),
  getters: {
    getUser: (state): IUser => state.user || {},
    getPermissions: (state): IPermission[] => state.user?.permissions || [],
    getPreferences: (state): IPreferences => state.user?.preferences || {},
    isAuthenticated: (state): boolean =>
      state.status === 'authenticated' && Boolean(state.user?.id),
    isSessionInitialized: (state): boolean => state.status !== 'unknown'
  },
  actions: {
    setAuthenticatedUser(user: IUser): void {
      const workspaceChanged =
        (this.user?.dashboard_only === true) !== (user.dashboard_only === true)
      if (this.status !== 'authenticated' || this.user?.id !== user.id || workspaceChanged) {
        clearSessionScope()
      }
      this.user = user
      this.status = 'authenticated'
    },
    markAnonymous(): void {
      clearSessionScope()
      this.user = null
      this.status = 'anonymous'
    },
    checkPermission(permissionName: string): boolean {
      return this.getPermissions.some((permission) => permission.codename === permissionName)
    },
    hasRole(app: string, role: string): boolean {
      return this.getPermissions.some(
        (permission) => permission.content_type?.app_label === app && permission.codename === role
      )
    },
    hasEffectiveRole(app: string, role: string): boolean {
      return hasEffectivePermission(this.getUser, `${app}.${role}`)
    },
    async bootstrap(force = false): Promise<SessionStatus> {
      if (!force && this.status !== 'unknown') return this.status

      this.loading = true
      try {
        const response = await fetchSession()
        if (response.state === 'authenticated' && response.user) {
          this.setAuthenticatedUser(response.user)
        } else {
          this.markAnonymous()
        }
      } catch (error) {
        clearSessionScope()
        this.user = null
        this.status =
          isAxiosError(error) && isAuthenticationFailure(error) ? 'anonymous' : 'unavailable'
      } finally {
        this.loading = false
      }
      return this.status
    },
    async login(credentials: LoginCredentials): Promise<IUser | null> {
      if (this.loading) return null
      const username = credentials.username
      this.loading = true
      try {
        const response = await createSession(credentials)
        if (response.state !== 'authenticated' || !response.user) {
          throw new Error('The server did not establish an authenticated session.')
        }
        this.setAuthenticatedUser(response.user)
        notifySuccess(errorText('Login successful', 'Oturum açıldı.'))
        return response.user
      } catch (error) {
        // A lost login reply can still establish the cookie. Never replay credentials.
        if (responseMayBeLost(error)) {
          try {
            const { state, user } = await fetchSession()
            if (state === 'authenticated' && user?.username === username) {
              this.setAuthenticatedUser(user)
              return user
            }
          } catch (checkError) {
            if (!isAxiosError(checkError) || !isAuthenticationFailure(checkError)) {
              clearSessionScope()
              this.user = null
              this.status = 'unavailable'
              return null
            }
          }
        }
        this.markAnonymous()
        notifyError(formatApiErrorFeedback(error))
        return null
      } finally {
        this.loading = false
      }
    },
    async logout(): Promise<void> {
      this.loading = true
      const account = this.user?.id
      try {
        await deleteSession().catch(async (error) => {
          const result = await checkSessionAfterWrite(error)
          if (result.state !== 'anonymous') throw error
        })
      } catch (error) {
        notifyError(formatApiErrorFeedback(error))
        throw error
      } finally {
        this.loading = false
      }

      if (this.user?.id !== account) return
      const message = errorText('Logout successful', 'Oturum kapatıldı.')
      this.markAnonymous()
      notifySuccess(message)
    },
    async updatePreference(preferences: IPreferences): Promise<void> {
      this.loading = true
      const account = this.user?.id
      try {
        const updated = await updateSessionPreferences(preferences).catch(async (error) => {
          const { user } = await checkSessionAfterWrite(error)
          if (!account || user?.id !== account || !user.preferences) throw error
          // Only scalar preferences can be compared without merging nested settings.
          const fields = Object.keys(preferences) as (keyof IPreferences)[]
          const actual = user.preferences
          if (
            !fields.length ||
            fields.some(
              (field) =>
                field === 'extra_settings' ||
                preferences[field] === undefined ||
                actual[field] !== preferences[field]
            )
          )
            throw error
          return actual
        })
        if (this.user?.id !== account) return
        if (this.user) this.user.preferences = updated
        notifySuccess(errorText('Preferences updated successfully.', 'Tercihleriniz güncellendi.'))
      } catch (error) {
        notifyError(formatApiErrorFeedback(error))
        throw error
      } finally {
        this.loading = false
      }
    },
    async updateProfile(profile: UserProfile): Promise<UserProfile> {
      const account = this.user?.id
      const updated = await updateSessionProfile(profile).catch(async (error) => {
        const { user } = await checkSessionAfterWrite(error)
        if (
          !account ||
          user?.id !== account ||
          profile.first_name !== user.first_name ||
          profile.last_name !== user.last_name ||
          profile.email !== user.email
        )
          throw error
        return profile
      })
      if (this.user?.id !== account) throw new DOMException('Session changed', 'AbortError')
      if (this.user) Object.assign(this.user, updated)
      notifySuccess(errorText('Profile updated successfully.', 'Profiliniz güncellendi.'))
      return updated
    },
    resetPasswordRequest(payload: object): Promise<void> {
      return requestPasswordReset(payload)
    },
    resetPasswordConfirm(payload: object): Promise<void> {
      return confirmPasswordReset(payload)
    },
    changePassword(payload: object): Promise<void> {
      return changeSessionPassword(payload)
    }
  }
})

function clearSessionScope(): void {
  cancelSessionScopedRequests()
  resetSessionScopedStores()
}

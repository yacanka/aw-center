import { canUseJiraDocuments } from '../models/jiraAccess'
import type { LocationQuery, RouteMeta, RouteRecordName } from 'vue-router'
import type { IUser } from '@/features/session/models/auth'
import {
  AUTHENTICATED_ACCESS,
  PUBLIC_ACCESS,
  resolveRouteAccess,
  type RouteAccessPolicy
} from '@/features/session/services/accessPolicy'
import type { SessionStatus } from '@/features/session/stores/session'

export interface SessionRouteTarget {
  name: RouteRecordName | null | undefined
  fullPath: string
  query?: LocationQuery
  meta: RouteMeta
}

export interface SessionRouteState {
  status: SessionStatus
  isAuthenticated: boolean
  getUser: IUser
  bootstrap: (force?: boolean) => Promise<SessionStatus>
}

/** Return the authenticated landing route for the user's workspace. */
export function authenticatedHomeRoute(user: IUser): { name: string } {
  return { name: user.dashboard_only === true ? 'compdocsHome' : 'home' }
}

/** Resolve navigation only after protected-route session bootstrap has completed. */
export async function resolveSessionRoute(
  target: SessionRouteTarget,
  session: SessionRouteState
): Promise<true | { name: string; query?: Record<string, string> }> {
  if (target.meta.public) {
    if (target.name === 'login') await session.bootstrap(true)
    if (
      session.isAuthenticated &&
      (target.name === 'login' || session.getUser.dashboard_only === true)
    ) {
      return authenticatedHomeRoute(session.getUser)
    }
    return true
  }

  await session.bootstrap(true)
  const user = session.isAuthenticated ? session.getUser : null
  const decision = resolveRouteAccess(resolvePolicy(target.meta), user)
  if (decision === 'login') {
    return { name: 'login', query: { redirect: target.fullPath } }
  }
  if (user?.dashboard_only === true && target.meta.certification !== true) {
    return authenticatedHomeRoute(user)
  }
  const tab = target.query?.jira_tab
  const documentRequest =
    target.name === 'jira' &&
    (tab === 'documents' ||
      tab === 'templateLibrary' ||
      (!tab && typeof target.query?.document_job === 'string'))
  if (decision === 'forbidden' || (documentRequest && user && !canUseJiraDocuments(user))) {
    return { name: 'unauthorized', query: { from: target.fullPath } }
  }
  return true
}

function resolvePolicy(meta: RouteMeta): RouteAccessPolicy {
  if (meta.public) return PUBLIC_ACCESS
  return meta.access || AUTHENTICATED_ACCESS
}

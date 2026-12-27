import assert from 'node:assert/strict'
import test from 'node:test'
import {
  AUTHENTICATED_ACCESS,
  PUBLIC_ACCESS,
  filterNavigationByAccess,
  hasEffectivePermission,
  navigationAccessPolicy,
  resolveRouteAccess,
  safePostLoginPath
} from '../../src/features/session/services/accessPolicy.ts'

const permission = (appLabel, codename) => ({ content_type: { app_label: appLabel }, codename })
const standardUser = { id: 7, is_active: true, permissions: [], group_details: [] }
const staffUser = { ...standardUser, id: 8, is_staff: true }
const superuser = { ...standardUser, id: 9, is_superuser: true }

test('denies anonymous protected routes and allows the explicit public policy', () => {
  assert.equal(resolveRouteAccess(AUTHENTICATED_ACCESS, null), 'login')
  assert.equal(resolveRouteAccess(PUBLIC_ACCESS, null), 'allow')
})

test('recognizes direct and group-derived Django permissions', () => {
  const directUser = { ...standardUser, permissions: [permission('ddf', 'view_ddf')] }
  const groupUser = {
    ...standardUser,
    group_details: [{ permissions: [permission('auth', 'view_user')] }]
  }
  assert.equal(hasEffectivePermission(directUser, 'ddf.view_ddf'), true)
  assert.equal(hasEffectivePermission(groupUser, 'auth.view_user'), true)
  assert.equal(hasEffectivePermission(groupUser, 'auth.delete_user'), false)
})

test('enforces granular user, DDF, and developer policies without legacy DCC permissions', () => {
  const viewer = { ...standardUser, permissions: [permission('auth', 'view_user')] }
  const ddfViewer = { ...standardUser, permissions: [permission('ddf', 'view_ddf')] }
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/users'), viewer), 'forbidden')
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/ddfAssistant'), ddfViewer), 'allow')
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/outlook'), standardUser), 'allow')
  assert.equal(
    resolveRouteAccess(navigationAccessPolicy('/accelerator/outlook'), standardUser),
    'allow'
  )
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/task/ecr'), standardUser), 'allow')
  assert.equal(
    resolveRouteAccess(navigationAccessPolicy('/developer/doors'), standardUser),
    'forbidden'
  )
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/developer/doors'), staffUser), 'allow')
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/users'), superuser), 'allow')
})

test('filters denied leaves and empty groups from navigation', () => {
  const menu = [
    { label: 'Home', key: '/home' },
    { label: 'Users', key: '/users' },
    { label: 'Developer', key: '/developer', children: [{ key: '/developer/doors' }] }
  ]
  assert.deepEqual(
    filterNavigationByAccess(menu, standardUser).map(({ key }) => key),
    ['/home']
  )
})

test('accepts only bounded internal post-login redirects', () => {
  assert.equal(safePostLoginPath('/jobs?page=2'), '/jobs?page=2')
  assert.equal(safePostLoginPath('//evil.example'), '/home')
  assert.equal(safePostLoginPath('https://evil.example'), '/home')
  assert.equal(safePostLoginPath('/login?redirect=/users'), '/home')
  assert.equal(safePostLoginPath(`/${'a'.repeat(600)}`), '/home')
})

test('limits the test data reset page to superusers', () => {
  const policy = navigationAccessPolicy('/developer/test-data')
  assert.equal(resolveRouteAccess(policy, null), 'login')
  assert.equal(resolveRouteAccess(policy, standardUser), 'forbidden')
  assert.equal(resolveRouteAccess(policy, staffUser), 'forbidden')
  assert.equal(resolveRouteAccess(policy, superuser), 'allow')
})

test('requires staff and explicit user authority', () => {
  const policy = navigationAccessPolicy('/users')
  assert.equal(resolveRouteAccess(policy, staffUser), 'forbidden')
  assert.equal(
    resolveRouteAccess(policy, { ...staffUser, permissions: [permission('auth', 'view_user')] }),
    'allow'
  )
  assert.equal(
    resolveRouteAccess(policy, { ...staffUser, permissions: [permission('auth', 'add_user')] }),
    'allow'
  )
})

test('management reporting requires an active administrator', () => {
  const policy = navigationAccessPolicy('/management-reports')
  assert.equal(resolveRouteAccess(policy, null), 'login')
  assert.equal(resolveRouteAccess(policy, { ...standardUser, is_active: false }), 'login')
  assert.equal(resolveRouteAccess(policy, standardUser), 'forbidden')
  assert.equal(resolveRouteAccess(policy, staffUser), 'allow')
  assert.deepEqual(filterNavigationByAccess([{ key: '/management-reports' }], null), [])
  assert.equal(filterNavigationByAccess([{ key: '/management-reports' }], standardUser).length, 0)
})

test('reserves Teamcenter technical tools for staff and allows personal document lookup', () => {
  const developer = navigationAccessPolicy('/developer/teamcenter')
  assert.equal(resolveRouteAccess(developer, standardUser), 'forbidden')
  assert.equal(resolveRouteAccess(developer, staffUser), 'allow')
  assert.equal(resolveRouteAccess(navigationAccessPolicy('/teamcenter'), standardUser), 'allow')
})

const CACHE_PREFIX = 'aw-center-shell-'
const CACHE_NAME = CACHE_PREFIX + '__AW_BUILD_ID__'
const SHELL_PATH = '/app/index.html'
// The build embeds the same-origin release inventory and its content digests.
const RELEASE_FILES = /* AW_RELEASE_FILES */ {}
const releasePaths = new Set(Object.keys(RELEASE_FILES))

self.addEventListener('install', (event) => {
  event.waitUntil(installRelease())
})

async function installRelease() {
  const cache = await caches.open(CACHE_NAME)
  const requests = Object.entries(RELEASE_FILES).map(
    ([url, integrity]) =>
      new Request(url, { integrity, credentials: 'omit', cache: 'reload', redirect: 'error' })
  )
  try {
    // addAll is atomic. A mixed deployment or incomplete download leaves the previous worker active.
    await cache.addAll(requests)
  } catch (error) {
    await caches.delete(CACHE_NAME)
    throw error
  }
}

self.addEventListener('activate', (event) => {
  event.waitUntil(activateRelease())
})

async function activateRelease() {
  const names = await caches.keys()
  const retired = names.filter(
    (name) => name !== CACHE_NAME && /^aw-center-shell-(?:v1|[a-f0-9]{24})$/.test(name)
  )
  await Promise.all(retired.map((name) => caches.delete(name)))
  await self.clients.claim()
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)
  if (
    request.method !== 'GET' ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith('/api/')
  )
    return
  let key
  if (
    request.mode === 'navigate' &&
    url.pathname.startsWith('/app/') &&
    (url.pathname === SHELL_PATH || !/\.[^/]+$/.test(url.pathname))
  ) {
    key = SHELL_PATH
  } else if (!url.search && releasePaths.has(url.pathname)) {
    key = url.pathname
  } else {
    return
  }
  // Fetch never creates a cache or stores a response from a user-selected URL.
  event.respondWith(
    caches.match(key, { cacheName: CACHE_NAME }).then((hit) => hit || fetch(request))
  )
})

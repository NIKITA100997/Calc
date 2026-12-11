const shell = 'assembly-shell-v1'

self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return
  if (event.request.mode === 'navigate' && /^\/assembly\/?$/.test(url.pathname)) {
    event.respondWith(fetch(event.request).catch(async () =>
      (await (await caches.open(shell)).match('/assembly')) || Response.error()
    ))
  } else if (url.pathname.startsWith('/assets/')) {
    event.respondWith(fetch(event.request).catch(async () =>
      (await (await caches.open(shell)).match(event.request)) || Response.error()
    ))
  }
})

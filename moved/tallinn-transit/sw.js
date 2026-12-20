// Tallinn liigub moved to /tallinn-transit/. Browsers that used the old address
// still run its service worker; this one replaces it, removes the data saved for
// the old address and sends open windows to the new one with their own query and
// hash. Other caches stay.
const OLD = self.registration.scope, NEW = new URL('/tallinn-transit/', OLD).href;
self.addEventListener('install', event => event.waitUntil((async () => {
  // Keep the old worker and its offline pack until the new address answers.
  if (!(await fetch(NEW, { cache: 'no-store' })).ok) throw new Error('New address is not available');
  await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name !== 'tallinn-mode-state' && !name.startsWith('tallinn-transit-')) continue;
    const cache = await caches.open(name);
    for (const request of await cache.keys()) if (request.url.startsWith(OLD)) await cache.delete(request);
    if (!(await cache.keys()).length) await caches.delete(name);
  }
  const windows = await self.clients.matchAll({ type: 'window' });
  await self.registration.unregister();
  for (const client of windows) {
    const { search, hash } = new URL(client.url);
    client.navigate(NEW + search + hash).catch(() => {});
  }
})()));

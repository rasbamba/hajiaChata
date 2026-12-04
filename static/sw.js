self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
// No private messages or media are cached by the service worker.
self.addEventListener('fetch',()=>{});

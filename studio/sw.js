/* WorkBuddy PWA Service Worker —— 离线缓存核心资产 */
const CACHE = 'wb-pwa-v50';
const CORE = [
  './', './index.html', './style.css', './app.js', './data.js',
  './workbuddy-icon-192.png', './workbuddy-icon-512.png'
];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', e => {
  if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  // 仅处理同源(本站)静态资源；Agnes / IMA 桥接等跨域请求直接走网络
  if (url.origin !== self.location.origin) return;
  // 网络优先：有网必拿最新版，断网才回缓存。
  // 避免改了代码、浏览器却一直吃旧缓存导致功能不更新（曾反复踩坑）。
  e.respondWith(
    fetch(req).then(resp => {
      if (resp && resp.ok && resp.type === 'basic') {
        const cp = resp.clone();
        caches.open(CACHE).then(c => c.put(req, cp));
      }
      return resp;
    }).catch(() => caches.match(req).then(hit => hit || caches.match('./index.html')))
  );
});

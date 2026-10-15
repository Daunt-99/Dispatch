'use strict';
const CACHE='dispatch-shell-__ASSET_VERSION__';
self.addEventListener('install',event=>event.waitUntil((async()=>{
 const response=await fetch('/static/built/manifest.json',{cache:'no-store'});if(!response.ok)throw Error('Asset manifest unavailable');const manifest=await response.json();
 const cache=await caches.open(CACHE);await cache.addAll(['/app','/static/manifest.webmanifest','/static/app-icon.svg','/static/vendor/leaflet.js?v=1.9.4','/static/vendor/leaflet.css?v=1.9.4','/static/tools.html',...Object.values(manifest).map(name=>'/static/built/'+name)]);
})()));
self.addEventListener('activate',event=>event.waitUntil((async()=>{for(const key of await caches.keys())if(key.startsWith('dispatch-shell-')&&key!==CACHE)await caches.delete(key);await self.clients.claim();})()));
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);if(event.request.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/api/'))return;
 if(event.request.mode==='navigate'&&(url.pathname==='/app'||url.pathname==='/app/')){event.respondWith(fetch(event.request).catch(async()=>{const saved=await caches.match('/app',{cacheName:CACHE});return saved||Response.error();}));return;}
 if(url.pathname.startsWith('/static/'))event.respondWith(caches.match(event.request,{cacheName:CACHE}).then(saved=>saved||fetch(event.request)));
});

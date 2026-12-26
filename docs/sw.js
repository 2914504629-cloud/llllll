// Scope limited to this project. Private requests and live JSON always use the network.
const key='llllll-desk-12.1';
const files=['./','./index.html','./football.html','./basketball.html','./manifest.json',
  './football.webmanifest','./basketball.webmanifest','./icon.svg','./icon-192.png','./icon-512.png'];
const urls=new Set(files.map(path=>new URL(path,self.registration.scope).href));
self.addEventListener('install',e=>e.waitUntil((async()=>{
  const cache=await caches.open(key);
  await cache.addAll(files);
  await self.skipWaiting();
})()));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
  for(const k of await caches.keys())if(k.startsWith('llllll-desk-')&&k!==key)await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener('fetch',e=>{
  const r=e.request;
  if(r.method!=='GET'||!urls.has(r.url))return;
  e.respondWith((async()=>{
    const cache=await caches.open(key);
    try{
      const response=await fetch(r,{cache:'no-cache'});
      if(response.ok)await cache.put(r,response.clone());
      return response;
    }catch(err){
      return await cache.match(r)||Response.error();
    }
  })());
});

/* 업무 노트 · 인터넷 없이도 열리게 (앱 파일만 저장, 내용은 잠긴 상태 그대로) */
var CACHE = "wnote-v20";
var FILES = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png"];
self.addEventListener("install", function(e){ e.waitUntil(caches.open(CACHE).then(function(c){ return c.addAll(FILES); }).then(function(){ return self.skipWaiting(); })); });
self.addEventListener("activate", function(e){ e.waitUntil(caches.keys().then(function(ks){ return Promise.all(ks.filter(function(k){ return k !== CACHE; }).map(function(k){ return caches.delete(k); })); }).then(function(){ return self.clients.claim(); })); });
self.addEventListener("fetch", function(e){
  var req = e.request; if(req.method !== "GET") return;
  var url = new URL(req.url); if(url.origin !== location.origin) return;
  var page = req.mode === "navigate" || /\/(index\.html)?$/.test(url.pathname);
  if(page){
    /* 앱 본체: 인터넷 되면 새 버전, 안 되면 저장된 것 */
    e.respondWith(fetch(req, {cache:"no-store"}).then(function(r){ var cp = r.clone(); caches.open(CACHE).then(function(c){ c.put("index.html", cp); }); return r; })
      .catch(function(){ return caches.match("index.html").then(function(r){ return r || caches.match("./"); }); }));
    return;
  }
  e.respondWith(caches.match(req).then(function(r){ return r || fetch(req).then(function(n){ var cp = n.clone(); caches.open(CACHE).then(function(c){ c.put(req, cp); }); return n; }); }));
});

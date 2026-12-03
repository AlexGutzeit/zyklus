/* Service Worker: Netz zuerst, ohne Netz die zuletzt geladene Oberfläche. API nie speichern.
   Alle Pfade relativ zum eigenen Ort (läuft auch unter einem Unterpfad). */
const CACHE = "zyklus-v28";
const SHELL = ["./", "index.html", "style.css", "app.js", "manifest.webmanifest",
               "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-512.png", "icons/icon.svg"];
const ROOT = new URL("./", self.location).pathname;
self.addEventListener("install", e=>{
  e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting()));
});
self.addEventListener("activate", e=>{
  e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));
});
self.addEventListener("fetch", e=>{
  const url = new URL(e.request.url);
  if(e.request.method !== "GET" || url.origin !== location.origin) return;
  if(!url.pathname.startsWith(ROOT) || url.pathname.startsWith(ROOT + "api/")) return;   // Daten nie speichern
  // Seitenaufrufe (auch ?einladung=…) liegen alle unter "./" im Speicher
  const key = e.request.mode === "navigate" ? ROOT : e.request;
  e.respondWith(
    fetch(e.request).then(res=>{
      if(res.ok && res.type === "basic"){ const copy = res.clone(); caches.open(CACHE).then(c=>c.put(key, copy)); }
      return res;
    }).catch(()=>caches.match(key).then(hit => hit || caches.match(ROOT)))
  );
});

/* Erinnerungen (Web-Push vom Sendedienst erinnerung.py) */
self.addEventListener("push", e=>{
  let d = {}; try{ d = e.data.json(); }catch{ d = {title:"Zyklus", body: e.data ? e.data.text() : ""}; }
  e.waitUntil(self.registration.showNotification(d.title || "Zyklus", {
    body: d.body || "", tag: d.tag || "zyklus", icon: "icons/icon-192.png", badge: "icons/favicon-32.png"}));
});
self.addEventListener("notificationclick", e=>{
  e.notification.close();
  e.waitUntil(self.clients.matchAll({type:"window", includeUncontrolled:true}).then(liste=>{
    const offen = liste.find(c=>c.url.startsWith(self.registration.scope));
    return offen ? offen.focus() : self.clients.openWindow(self.registration.scope);
  }));
});

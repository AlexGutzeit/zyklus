/* Zyklus PWA — Frontend-Logik (vanilla JS) */
const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);
const PHASE_COLORS = {menstrual:"#e0526e", follikular:"#4ade80", fertile:"#2dd4bf",
                      ovulation:"#fbbf24", lueal:"#8b5cf6", pms:"#6366f1"};
const PHASE_NAMES = {menstrual:"Menstruationsphase", follikular:"Follikelphase", fertile:"Fruchtbare Tage",
                     ovulation:"Eisprung", lueal:"Lutealphase", pms:"PMS-Tage"};
const SYMPTOME = ["Krämpfe","Kopfschmerz","Müdigkeit","Heißhunger","Brust empfindlich","Akne",
                  "Blähungen","Übelkeit","Rückenschmerz","Schlaf schlecht","Reizbar","Libido hoch"];
const SCHLEIM = ["trocken","feucht","cremig","spinnbar","wässrig"];
const LH = ["negativ","positiv"];
const STIMMUNGEN = ["😄 top","🙂 gut","😐 okay","😕 tief","😢 schlecht","🥰 verliebt","😤 gereizt"];
// von = null → eigener Zyklus, sonst ID der Person, deren freigegebenen Zyklus man liest
let state = {me:null, today:null, calMonth:null, sheetDate:null, sheetLog:null, von:null, view:"home"};

/* Alle Pfade relativ zur App-Wurzel — läuft so auch unter einem Unterpfad wie example.org/zyklus/ */
const ROOT = location.pathname.replace(/[^/]*$/, "");      // z. B. "/zyklus/"
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const merk = {   // Browserspeicher nur für Bequemlichkeit (gewählte Person, angefangene Freigabe)
  get(k, s=localStorage){ try{ return s.getItem(k); }catch{ return null; } },
  set(k, v, s=localStorage){ try{ v==null ? s.removeItem(k) : s.setItem(k, v); }catch{} },
};

/* ---------- API ---------- */
async function api(path, opts={}){
  const headers = {"Content-Type":"application/json","X-Requested-With":"zyklus-app"};
  const r = await fetch(ROOT + path.replace(/^\//, ""), {headers, credentials:"same-origin",
    body: opts.body ? JSON.stringify(opts.body) : undefined, method: opts.method || (opts.body?"POST":"GET")});
  const data = await r.json().catch(()=>({}));
  if(r.status === 403 && /[?&]von=/.test(path)){        // Freigabe wurde inzwischen zurückgenommen
    waehle(null); toast("Diese Freigabe gibt es nicht mehr"); setTimeout(boot, 1200);
  }
  if(!r.ok) throw new Error(data.fehler || ("Fehler " + r.status));
  return data;
}
// Lese-Pfad für den gerade gewählten Zyklus
const vq = path => state.von ? path + (path.includes("?") ? "&" : "?") + "von=" + state.von : path;
const fremd = () => state.von != null;
function toast(msg){ const t=$("#toast"); t.textContent=msg; t.classList.remove("hidden");
  clearTimeout(t._h); t._h=setTimeout(()=>t.classList.add("hidden"), 2600); }
const fmtDE = iso => { if(!iso) return "—"; const [y,m,d]=iso.split("-"); return `${d}.${m}.${y}`; };
const komma = x => x == null ? "—" : String(x).replace(".", ",");
const fmtKurz = iso => iso ? `${+iso.slice(8,10)}.${+iso.slice(5,7)}.` : "—";      // 7.12.
const fmtWT = iso => ["So","Mo","Di","Mi","Do","Fr","Sa"][new Date(iso+"T12:00:00").getDay()] + " " + fmtKurz(iso);
const fmtTs = ts => new Date(ts*1000).toLocaleDateString("de-DE", {day:"2-digit", month:"2-digit", year:"numeric"});
// Lokales Datum (toISOString wäre UTC → zwischen 0 und 1/2 Uhr der Vortag)
const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`; };

/* ---------- Views ---------- */
function show(view){
  $$(".view").forEach(v=>v.classList.add("hidden"));
  $("#"+view).classList.remove("hidden");
  $$(".tabbtn").forEach(b=>b.classList.toggle("active", "view-"+b.dataset.view===view));
  $("#tabbar").classList.toggle("hidden", !["view-home","view-calendar","view-stats","view-profile"].includes(view));
  state.view = view.slice(5);
  renderSwitch();
}
function ladeAnsicht(v){
  if(v==="calendar") loadCalendar(); if(v==="stats") loadStats(); if(v==="profile") loadProfile();
  if(v==="home") loadToday();
}
$$(".tabbtn").forEach(b=>b.addEventListener("click", ()=>{ show("view-"+b.dataset.view); ladeAnsicht(b.dataset.view); }));

/* ---------- Umschalter: eigener Zyklus / freigegebene ---------- */
function personen(){
  const me = state.me; if(!me) return [];
  return [...(me.selbst_eintragen ? [{id:null, display_name:"Ich"}] : []), ...me.sichtbar];
}
function waehle(id){ state.von = id; merk.set("zyklus-von", id==null ? null : String(id)); }
function renderSwitch(){
  const box = $("#person-switch"), liste = personen();
  const zeigen = ["home","calendar","stats"].includes(state.view) && liste.length > 1;
  box.classList.toggle("hidden", !zeigen);
  if(!zeigen) return;
  box.innerHTML = liste.map(p=>`<button class="chip${p.id===state.von?" on":""}" data-pid="${p.id??""}">` +
    `${p.id==null ? "🌙 Ich" : "👁 " + esc(p.display_name)}</button>`).join("");
  box.querySelectorAll("[data-pid]").forEach(b=>b.onclick=()=>{
    waehle(b.dataset.pid ? +b.dataset.pid : null); renderSwitch(); ladeAnsicht(state.view);
  });
}

/* ---------- Auth ---------- */
$("#auth-form").addEventListener("submit", async e=>{
  e.preventDefault(); $("#auth-error").classList.add("hidden");
  try{
    await api("/api/login", {body:{username:$("#auth-username").value, password:$("#auth-pw").value}});
    history.replaceState(null,"",ROOT);
    await boot();
  }catch(err){ const el=$("#auth-error"); el.textContent=err.message; el.classList.remove("hidden"); }
});
$("#btn-logout").addEventListener("click", async ()=>{ await api("/api/logout",{body:{}}); location.href=ROOT; });

/* ---------- Zugang anfragen (ohne Einladung) ---------- */
$("#zur-anfrage").addEventListener("click", ()=>{ $("#anf-error").classList.add("hidden"); show("view-anfrage"); });
$("#anf-zurueck").addEventListener("click", ()=> show("view-auth"));
$("#anf-ok-login").addEventListener("click", ()=> show("view-auth"));
$("#anfrage-form").addEventListener("submit", async e=>{
  e.preventDefault(); const err = $("#anf-error"); err.classList.add("hidden");
  if($("#anf-pw").value !== $("#anf-pw2").value){ err.textContent = "Die Passwörter stimmen nicht überein"; return err.classList.remove("hidden"); }
  try{
    await api("/api/anfrage", {body:{username:$("#anf-username").value, display_name:$("#anf-display").value,
      password:$("#anf-pw").value, password2:$("#anf-pw2").value, nachricht:$("#anf-nachricht").value}});
    $("#auth-username").value = $("#anf-username").value.trim().toLowerCase();
    ["#anf-pw","#anf-pw2","#anf-nachricht"].forEach(s=>$(s).value = "");
    show("view-anfrage-ok");
  }catch(x){ err.textContent = x.message; err.classList.remove("hidden"); }
});
/* Zähler offener Anfragen (nur Admin): Profil-Reiter + Verwaltung */
function zeigeZaehler(n){
  [$("#tab-zaehler"), $("#anfr-zahl")].forEach(z=>{ z.textContent = n; z.classList.toggle("hidden", !n); });
}

/* ---------- Registrierung per Einladungslink (…/zyklus/?einladung=CODE) ---------- */
let regCode = null;
const einladungsLink = code => location.origin + ROOT + "?einladung=" + encodeURIComponent(code);
function initRegisterIfLink(){
  const code = new URLSearchParams(location.search).get("einladung");
  if(!code || !/^[A-Za-z0-9]+$/.test(code)) return false;
  regCode = code.toUpperCase();
  show("view-register");
  api("/api/invite-status?code="+regCode).then(r=>{
    $("#reg-status").textContent = r["gültig"] ? "✅ Einladungscode gültig — leg los!"
      : r.grund === "abgelaufen" ? "⏳ Dieser Einladungslink ist abgelaufen (30 Tage) — bitte beim Admin einen neuen holen."
      : "⚠️ Dieser Code ist schon benutzt oder ungültig.";
    if(!r["gültig"]) $("#reg-submit").disabled = true;
  }).catch(()=>{ $("#reg-status").textContent = "⚠️ Einladungscode ungültig."; $("#reg-submit").disabled = true; });
  return true;
}
$("#reg-form").addEventListener("submit", async e=>{
  e.preventDefault(); $("#reg-error").classList.add("hidden");
  const pw = $("#reg-pw").value;
  if(pw !== $("#reg-pw2").value){
    const el=$("#reg-error"); el.textContent="Die Passwörter stimmen nicht überein"; el.classList.remove("hidden"); return;
  }
  try{
    await api("/api/register", {body:{code:regCode, username:$("#reg-username").value,
      display_name:$("#reg-display").value, password:pw, password2:$("#reg-pw2").value}});
    history.replaceState(null,"",ROOT);
    toast("Willkommen! 🎉"); await boot();
  }catch(err){ const el=$("#reg-error"); el.textContent=err.message; el.classList.remove("hidden"); }
});

/* ---------- Passwort per Einmal-Link (…/zyklus/?passwort=TOKEN) ---------- */
let setupToken = null;
function initSetupIfLink(){
  const tok = new URLSearchParams(location.search).get("passwort");
  if(!tok || !/^[A-Za-z0-9_-]{16,64}$/.test(tok)) return false;
  setupToken = tok;
  show("view-setup");
  api("/api/setup-status?token="+encodeURIComponent(tok)).then(r=>{
    if(r["gültig"]){
      $("#setup-status").textContent = "Für das Konto „" + r.username + "“ — leg ein neues Passwort fest.";
      $("#setup-username").value = r.username;          // damit der Passwort-Manager den Namen mitspeichert
      $("#setup-submit").disabled = false;
    } else $("#setup-status").textContent = "⚠️ Dieser Link ist schon benutzt oder abgelaufen.";
  }).catch(()=>{ $("#setup-status").textContent = "⚠️ Link konnte nicht geprüft werden."; });
  return true;
}
$("#setup-form").addEventListener("submit", async e=>{
  e.preventDefault(); $("#setup-error").classList.add("hidden");
  try{
    await api("/api/setup", {body:{token:setupToken, neu:$("#setup-pw").value, neu2:$("#setup-pw2").value}});
    history.replaceState(null,"",ROOT);
    toast("Passwort gespeichert 🔑"); await boot();
  }catch(err){ const el=$("#setup-error"); el.textContent=err.message; el.classList.remove("hidden"); }
});

/* ---------- Freigabe annehmen (…/zyklus/?freigabe=TOKEN) ---------- */
// Der Schlüssel wird bis nach der Anmeldung im Tab gemerkt und sofort aus der Adresszeile entfernt.
const FG_KEY = "zyklus-freigabe";
function freigabeAusLink(){
  const tok = new URLSearchParams(location.search).get("freigabe");
  if(tok && /^[A-Za-z0-9_-]{16,64}$/.test(tok)){ merk.set(FG_KEY, tok, sessionStorage); history.replaceState(null,"",ROOT); }
  return merk.get(FG_KEY, sessionStorage);
}
async function zeigeFreigabe(tok){
  show("view-freigabe");
  const st = $("#fg-status"), ok = $("#fg-ok");
  ok.disabled = true; ok.textContent = "Annehmen 💜";
  let r; try{ r = await api("/api/freigabe/status?token="+encodeURIComponent(tok)); }
  catch(e){ st.textContent = "⚠️ Link konnte nicht geprüft werden."; return; }
  if(!r["gültig"]) st.textContent = "⚠️ Dieser Link ist schon benutzt, zurückgezogen oder abgelaufen (7 Tage). Bitte um einen neuen.";
  else if(r.eigener) st.textContent = "Das ist dein eigener Freigabe-Link — schick ihn an die Person, die mitlesen soll.";
  else if(r.schon){ st.textContent = `Du siehst den Zyklus von ${r.von} schon.`; }
  else { st.textContent = `${r.von} möchte den eigenen Zyklus mit dir teilen.`; ok.disabled = false; }
}
$("#fg-ok").addEventListener("click", async ()=>{
  try{ const r = await api("/api/freigabe/annehmen", {body:{token:merk.get(FG_KEY, sessionStorage)}});
    merk.set(FG_KEY, null, sessionStorage); waehle(r.von.id);
    toast(`Du siehst jetzt den Zyklus von ${r.von.display_name} 💜`); await boot();
  }catch(e){ toast(e.message); }
});
$("#fg-no").addEventListener("click", ()=>{ merk.set(FG_KEY, null, sessionStorage); boot(); });

/* ---------- Boot ---------- */
async function boot(){
  if(initSetupIfLink()) return;
  if(initRegisterIfLink()) return;
  const fgTok = freigabeAusLink();
  try{ state.me = await api("/api/me"); }
  catch{ $("#auth-freigabe").classList.toggle("hidden", !fgTok); show("view-auth"); return; }
  $("#home-name").textContent = state.me.user.display_name;
  zeigeZaehler(state.me.anfragen_offen || 0);
  if(fgTok) return zeigeFreigabe(fgTok);
  // gewählte Person nur behalten, wenn die Freigabe noch besteht
  const gemerkt = merk.get("zyklus-von");
  const ids = state.me.sichtbar.map(p=>p.id);
  waehle(gemerkt && ids.includes(+gemerkt) ? +gemerkt : null);
  if(!state.me.selbst_eintragen && state.von == null && ids.length) waehle(ids[0]);
  if(!state.me.onboarded && state.me.user.role!=="admin"){
    show("view-onboarding"); setupOnboarding(); return;
  }
  show("view-home"); loadToday();
}

/* ---------- Onboarding ---------- */
function setupOnboarding(){
  $("#ob-start").value = todayISO();
  $("#ob-end").value = "";
}
$("#ob-done").addEventListener("click", async ()=>{
  try{
    await api("/api/period", {body:{start:$("#ob-start").value, end:$("#ob-end").value || null}});
    toast("Alles gespeichert ✨"); await boot();
  }catch(e){ toast(e.message); }
});
$("#ob-skip").addEventListener("click", async ()=>{
  try{ await api("/api/settings", {body:{}}); await boot(); }catch(e){ toast(e.message); }
});
$("#ob-nur-lesen").addEventListener("click", async ()=>{
  try{ await api("/api/settings", {body:{selbst_eintragen:false}}); await boot(); }catch(e){ toast(e.message); }
});

/* ---------- Heute ---------- */
async function loadToday(){
  // Kein eigener Zyklus und (noch) keine Freigabe: nur der Hinweis
  const leer = state.me && !state.me.selbst_eintragen && !fremd();
  $("#nur-lesen-card").classList.toggle("hidden", !leer);
  ["#today-card","#info-card",".mini-stats"].forEach(s=>$(s).classList.toggle("hidden", leer));
  if(leer){ $("#quick-row").classList.add("hidden"); $("#partner-banner").classList.add("hidden"); return; }
  let t; try{ t = await api(vq("/api/today")); }catch(e){ return toast(e.message); }
  state.today = t;
  $("#partner-banner").classList.toggle("hidden", !t.fremd);
  if(t.fremd) $("#partner-banner").textContent = "Du siehst den Zyklus von " + t.zyklus_person + " — nur lesen 💜";
  $("#quick-row").classList.toggle("hidden", t.fremd);
  $("#info-title").textContent = t.fremd ? "Was heute bei " + t.zyklus_person + " passiert" : "Was heute in dir passiert";
  $("#fertile-banner").classList.add("hidden");
  $("#hinweise").innerHTML = "";
  if(!t.has_data){
    $("#phase-title").textContent = "Noch keine Daten";
    $("#phase-title").style.color = "";
    $("#phase-sub").textContent = t.fremd ? t.zyklus_person + " hat noch keine Periode eingetragen."
                                          : "Trag deine letzte Periode ein, damit die Reise losgehen kann.";
    $("#ring-day").textContent = "–"; $("#ring-emoji").textContent="🌙";
    zeichneRing(null); ["#test-card","#schwanger-card"].forEach(s=>$(s).classList.add("hidden"));
    $("#ring-unit").textContent = ". Tag";
    ["#info-hormone","#info-energie","#info-sport","#info-power","#info-liebe"].forEach(s=>$(s).textContent="—");
    ["#stat-next","#stat-ov","#stat-avg"].forEach(s=>$(s).textContent="—");
    return;
  }
  const sw = t.schwanger;
  $("#schwanger-card").classList.toggle("hidden", !sw);
  [".mini-stats", "#info-card"].forEach(s=>$(s).classList.toggle("hidden", !!sw));
  ["#q-period-start","#q-period-end"].forEach(s=>$(s).classList.toggle("hidden", !!sw));
  $("#ring-unit").textContent = sw ? "" : ". Tag";
  if(sw) return zeigeSchwanger(t);
  const col = PHASE_COLORS[t.phase] || "#8b5cf6";
  $("#ring-emoji").textContent = t.phase_emoji;
  $("#ring-day").textContent = t.cycle_day;
  zeichneRing(t);
  $("#phase-title").textContent = PHASE_NAMES[t.phase] || t.phase_title;
  $("#phase-title").style.color = col;
  $("#phase-sub").textContent = `Tag ${t.cycle_day} von ~${t.zyklus_laenge}` +
    (t.cycle_ref!=="dokumentiert" ? " · Zyklusbeginn prognostiziert" : "") +
    (t.dpo ? ` · ${t.dpo}. Tag nach Eisprung` : "");
  // Fruchtbarkeit in zwei Stufen; die Unsicherheit des Eisprungs ist schon eingerechnet
  const fb = $("#fertile-banner");
  fb.classList.remove("hidden","ovu","hoch");
  const spitze = t.hoch_start ? `${fmtKurz(t.hoch_start)}–${fmtKurz(t.hoch_end)}` : null;
  let zeile = null;
  if(t.phase==="ovulation" && t.fruchtbarkeit){ fb.classList.add("ovu");
    zeile = t.eisprung_quelle ? `✨ Heute Eisprung (laut ${t.eisprung_quelle}) — sehr fruchtbar`
      : `✨ Heute wahrscheinlich Eisprung (±${t.eisprung_unsicher} ${t.eisprung_unsicher===1?"Tag":"Tage"}) — sehr fruchtbar`; }
  else if(t.fruchtbarkeit===2){ fb.classList.add("hoch"); zeile = `💗 Sehr fruchtbar — Spitzentage etwa ${spitze}`; }
  else if(t.fruchtbarkeit===1) zeile = `🌊 Fruchtbar möglich — Fenster etwa ${fmtKurz(t.fertile_start)}–${fmtKurz(t.fertile_end)}` +
    (spitze ? `, am fruchtbarsten ${spitze}` : ", Spitzentage nicht sicher vorhersagbar");
  if(zeile){ fb.textContent = zeile; const k = document.createElement("small");
    k.textContent = t.ziel==="verhuetung" ? "Nicht ungeschützt! Die Schätzung ist kein Verhütungsschutz"
      : (t.eisprung_quelle ? `Mit deinen Zeichen (${t.eisprung_quelle}) gerechnet` : "Kalender-Schätzung aus deinen Zyklen") +
        (t.ziel==="kinderwunsch" ? "" : " — kein Verhütungsschutz");
    fb.appendChild(k); }
  else fb.classList.add("hidden");
  zeigeTest(t.test, t.ziel, t.fremd);
  $("#info-hormone").textContent = t.hormone;
  $("#info-energie").textContent = t.energie;
  $("#info-sport").textContent = t.sport;
  $("#info-power").textContent = t.power;
  $("#info-liebe").textContent = t.liebe;
  const hb = $("#hinweise"); hb.innerHTML = "";
  (t.hinweise||[]).forEach(h=>{ const d=document.createElement("div"); d.className="hinweis"; d.textContent=h; hb.appendChild(d); });
  $("#stat-next").textContent = t.until_next<=0 ? "jetzt!" : t.until_next+" T";
  $("#stat-next-l").textContent = `bis zur Periode · etwa ${fmtKurz(t.next_period_frueh)}–${fmtKurz(t.next_period_spaet)}`;
  $("#stat-ov").textContent = fmtKurz(t.ovulation_date);
  $("#stat-ov-l").textContent = `Eisprung (±${t.eisprung_unsicher} ${t.eisprung_unsicher===1?"Tag":"Tage"})`;
  $("#stat-avg").textContent = t.avg_used + " T";
}
/* Zykluskarte im Ring: ein Abschnitt je Zyklustag, ab 12 Uhr im Uhrzeigersinn; vergangene Tage kräftig */
function zeichneRing(t){
  if(!t || !t.karte) return zeichneSegmente([], 0);
  zeichneSegmente(t.karte.map(k => k.o ? "#fbbf24" : k.p ? "#e0526e" : k.f===2 ? "#2dd4bf" :
                                    k.f===1 ? "rgba(45,212,191,.5)" : "rgba(255,255,255,.16)"), t.cycle_day);
}
/* farben[i] = Abschnitt i+1; pos = aktueller Abschnitt (Punkt), spätere blasser */
function zeichneSegmente(farben, pos){
  const svg = $("#ring");
  svg.querySelectorAll("path,.heute").forEach(e=>e.remove());
  if(!farben.length) return;
  const NS = "http://www.w3.org/2000/svg", n = farben.length, schritt = 360/n, luecke = Math.min(1.6, schritt*.25);
  const punkt = w => { const r = w*Math.PI/180; return [60 + 52*Math.sin(r), 60 - 52*Math.cos(r)]; };
  farben.forEach((farbe, i)=>{
    const [x0,y0] = punkt(i*schritt + luecke/2), [x1,y1] = punkt((i+1)*schritt - luecke/2);
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", `M${x0.toFixed(2)} ${y0.toFixed(2)} A52 52 0 0 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`);
    p.setAttribute("stroke", farbe);
    if(i+1 > pos) p.setAttribute("opacity", ".55");
    svg.appendChild(p);
  });
  const [hx,hy] = punkt((Math.min(pos, n)-.5)*schritt);
  const c = document.createElementNS(NS, "circle");
  c.setAttribute("cx", hx.toFixed(2)); c.setAttribute("cy", hy.toFixed(2)); c.setAttribute("r", "6"); c.setAttribute("class", "heute");
  svg.appendChild(c);
}
/* Schwangerschaft: Ring = 40 Wochen (Trimester-Farben), Meilensteine der Vorsorge */
function zeigeSchwanger(t){
  const s = t.schwanger;
  $("#ring-emoji").textContent = "🤰"; $("#ring-day").textContent = s.ssw;
  zeichneSegmente(Array.from({length:40}, (_, w) => w < 13 ? "#ff7aa2" : w < 28 ? "#a78bfa" : "#2dd4bf"), s.wochen + 1);
  $("#phase-title").textContent = `${s.ssw_nr}. Schwangerschaftswoche`;
  $("#phase-title").style.color = "#a78bfa";
  $("#phase-sub").textContent = `Errechneter Termin ${fmtWT(s.et)}${s.et.slice(0,4)}` +
    (s.bis_et >= 0 ? ` · noch ${s.bis_et} ${s.bis_et===1?"Tag":"Tage"}` : ` · seit ${-s.bis_et} Tagen überschritten`);
  $("#fertile-banner").classList.add("hidden"); $("#test-card").classList.add("hidden");
  $("#hinweise").innerHTML = "";
  $("#sw-titel").textContent = `🤰 ${s.trimester}. Trimester` + (t.fremd ? ` · ${t.zyklus_person}` : "");
  $("#sw-text").textContent = s.meilenstein;
  const n = $("#sw-naechstes");
  n.classList.toggle("hidden", !s.naechstes);
  if(s.naechstes) n.textContent = `Als Nächstes (ab der ${s.naechstes.ab}. SSW): ${s.naechstes.text}`;
  $("#sw-grundlage").textContent = `Termin berechnet aus: ${s.et_grundlage}. Mutterschutz ab ${fmtDE(s.mutterschutz)}. ` +
    "Den genauen Termin legt die Frauenärztin per Ultraschall fest.";
}
/* Wann ein Schwangerschaftstest etwas aussagt (nach dem geschätzten Eisprung des laufenden Zyklus) */
function zeigeTest(te, ziel, fremdLesen){
  if(te && ziel==="verhuetung" && te.stand!=="sicher") te = null;   // beim Verhüten erst, wenn die Periode ausbleibt
  $("#test-card").classList.toggle("hidden", !te);
  $("#test-positiv").classList.toggle("hidden", !te || fremdLesen || te.stand==="spaeter");
  if(!te) return;
  const si = fmtWT(te.sicher);
  $("#test-text").textContent = {
    spaeter: `Frühtest frühestens ab ${fmtWT(te.frueh)}, ein normaler Test ist zuverlässig ab ${si}`,
    frueh: `Ein Frühtest kann jetzt schon anschlagen — negativ heißt aber noch nichts. Zuverlässig ab ${si}`,
    sicher: "Ein normaler Schwangerschaftstest ist jetzt aussagekräftig."}[te.stand];
  $("#test-hint").textContent = {
    spaeter: "Falls ihr schwanger werden möchtet oder es eine Verhütungspanne gab. Vorher zeigt kein Test etwas an: " +
             "das Schwangerschaftshormon hCG entsteht erst nach der Einnistung, etwa 6–10 Tage nach dem Eisprung.",
    frueh: "Frühtest (10 mIU/ml) am besten mit Morgenurin. Negativ? Nach 2–3 Tagen wiederholen.",
    sicher: "Negativ, und die Periode bleibt weiter aus? Nach ein paar Tagen wiederholen oder zur Frauenärztin."}[te.stand];
}
$("#q-period-start").addEventListener("click", async ()=>{
  try{ await api("/api/period",{body:{start:todayISO(), end:null}}); toast("Notiert: Periode gestartet 🩸"); loadToday(); }catch(e){toast(e.message);}
});
$("#q-period-end").addEventListener("click", async ()=>{
  const t=state.today; if(!t||!t.has_data) return toast("Erst Periode starten");
  // Immer die letzte EINGETRAGENE Periode beenden (cycle_start kann eine Prognose sein)
  const lastStart = t.letzter_beginn || t.cycle_start;
  let end = todayISO();
  const tage = (new Date(end+"T12:00:00") - new Date(lastStart+"T12:00:00")) / 86400000;
  if(tage > 14) return toast("Keine laufende Periode — bitte zuerst „Periode gestartet“ drücken oder im Profil nachtragen");
  if(end <= lastStart) end = lastStart; // Edge: selber Tag
  try{ await api("/api/period",{body:{start:lastStart, end}}); toast("Periode beendet ✅ — Zyklus wird neu berechnet"); loadToday(); }catch(e){toast(e.message);}
});
$("#q-log").addEventListener("click", ()=> openSheet(todayISO(), true));
$("#test-positiv").addEventListener("click", async ()=>{
  if(!confirm("Schwangerschaft eintragen? Statt Zyklus-Vorhersagen zeigt die App dann Schwangerschaftswoche und Termin.\n" +
              "Beenden geht jederzeit im Profil.")) return;
  try{ await api("/api/schwanger", {body:{an:true}}); toast("Herzlichen Glückwunsch 💜"); loadToday(); }catch(e){ toast(e.message); }
});

/* ---------- Kalender ---------- */
const WOCHEN = ["Mo","Di","Mi","Do","Fr","Sa","So"];
function setupCalHead(){
  $("#cal-prev").addEventListener("click", ()=>{ state.calMonth = shiftMonth(state.calMonth,-1); loadCalendar(); });
  $("#cal-next").addEventListener("click", ()=>{ state.calMonth = shiftMonth(state.calMonth, 1); loadCalendar(); });
  $("#cal-weekdays").innerHTML = WOCHEN.map(w=>`<span>${w}</span>`).join("");
}
function shiftMonth(ym, n){
  let [y,m] = ym.split("-").map(Number); m += n;
  y += Math.floor((m-1)/12); m = ((m-1)%12+12)%12 + 1;
  return `${y}-${String(m).padStart(2,"0")}`;
}
async function loadCalendar(){
  if(!state.calMonth) state.calMonth = todayISO().slice(0,7);
  const ym = state.calMonth;
  const MONATE = ["Januar","Februar","März","April","Mai","Juni","Juli","August","September","Oktober","November","Dezember"];
  $("#cal-title").textContent = MONATE[+ym.slice(5,7)-1]+" "+ym.slice(0,4);
  let data; try{ data = await api(vq("/api/calendar?monat="+ym)); }catch(e){ return toast(e.message); }
  const grid = $("#cal-grid"); grid.innerHTML = "";
  if(!state.calSel || state.calSel.slice(0,7)!==ym)
    state.calSel = todayISO().slice(0,7)===ym ? todayISO() : null;
  const first = new Date(ym+"-01T12:00:00");
  const lead = (first.getDay()+6)%7;
  for(let i=0;i<lead;i++) grid.insertAdjacentHTML("beforeend", `<div class="cal-cell blank"></div>`);
  for(const d of data.tage){
    const cls = ["cal-cell"];
    if(d.date===todayISO()) cls.push("today");
    if(d.date===state.calSel) cls.push("sel");
    if(d.schwanger) cls.push(d.et ? "et" : "ssw");
    else if(d.period) cls.push("period");
    else if(d.predicted_period) cls.push("predicted");
    else if(d.ovulation) cls.push("ovu");
    else if(d.fruchtbarkeit) cls.push("fertile", ...(d.fruchtbarkeit===2 ? ["hoch"] : []));
    const el = document.createElement("div");
    el.className = cls.join(" ");
    el.innerHTML = `<span class="cd">${d.schwanger || d.cycle_day || ""}</span>` +
      (d.has_log?'<span class="logdot">•</span>':"") +
      `${+d.date.slice(8,10)}` +
      (d.ovulation?'<span class="dots">✨</span>':"") + (d.test?'<span class="dots">🧪</span>':"") + (d.et?'<span class="dots">👶</span>':"");
    el.addEventListener("click", ()=>{
      state.calSel = d.date;
      $$("#cal-grid .cal-cell.sel").forEach(c=>c.classList.remove("sel"));
      el.classList.add("sel");
      showCalDetail(d);
    });
    grid.appendChild(el);
  }
  showCalDetail(data.tage.find(t=>t.date===state.calSel));
}
/* Erklärung zum gewählten Tag direkt unter dem Kalender */
function showCalDetail(day){
  const box = $("#cal-detail");
  box.classList.toggle("hidden", !day);
  if(!day) return;
  const t = dayInfo(day.date, day);
  $("#cal-detail-title").textContent = t.title;
  $("#cal-detail-sub").textContent = t.sub;
  $("#cal-detail-info").innerHTML = t.body;
  const btn = $("#cal-detail-log");
  btn.classList.toggle("hidden", fremd() || !state.me?.selbst_eintragen || day.date > todayISO());
  btn.onclick = ()=> openSheet(day.date, true);
}
function dayInfo(date, day){
  const dObj = new Date(date+"T12:00:00");
  const title = WOCHEN[(dObj.getDay()+6)%7]+", "+fmtDE(date);
  let sub = "", body = "";
  if(day && day.schwanger){
    sub = `Schwangerschaftswoche ${day.schwanger}`;
    if(day.et) body += `<div class="hinweis">👶 Errechneter Geburtstermin</div>`;
  } else if(day && day.cycle_day){
    sub = `${PHASE_NAMES[day.phase]||day.phase} · Zyklustag ${day.cycle_day}` + (day.abgeschlossen ? " · Rückblick" : "");
    body = `<p class="sub">${dayText(day)}</p>`;
    const pm = `±${day.eisprung_unsicher} ${day.eisprung_unsicher===1?"Tag":"Tage"}`;
    if(day.ovulation) body += `<div class="hinweis">✨ Wahrscheinlichster Eisprungtag (${pm}) — sehr fruchtbar</div>`;
    else if(day.fruchtbarkeit===2) body += `<div class="hinweis">💗 Sehr fruchtbar — einer der Spitzentage</div>`;
    else if(day.fruchtbarkeit===1) body += `<div class="hinweis">🌊 Fruchtbar möglich — der Eisprung kann um ${pm} abweichen</div>`;
    if(day.eisprung_quelle && day.ovulation) body += `<p class="hint">Bestätigt per ${esc(day.eisprung_quelle)}.</p>`;
    else if(day.abgeschlossen && day.fruchtbarkeit) body += `<p class="hint">Rückblickend vom tatsächlichen nächsten Periodenbeginn aus gerechnet.</p>`;
  } else sub = "Außerhalb der berechenbaren Zykluszeit";
  if(day && day.test==="frueh") body += `<div class="hinweis">🧪 Ab heute kann ein Frühtest anschlagen (negativ heißt noch nichts)</div>`;
  if(day && day.log) body += eintragText(day.log);
  if(day && day.test==="sicher") body += `<div class="hinweis">🧪 Ab heute ist ein normaler Schwangerschaftstest zuverlässig, falls die Periode ausbleibt</div>`;
  return {title, sub, body};
}

/* ---------- Tages-Sheet (nur noch zum Notieren) ---------- */
async function openSheet(date, forceLog){
  state.sheetDate = date;
  const [y,m] = date.split("-").map(Number);
  let data; try{ data = await api(vq("/api/calendar?monat="+(y+"-"+String(m).padStart(2,"0")))); }catch(e){ return toast(e.message); }
  const day = data.tage.find(t=>t.date===date);
  const t = dayInfo(date, day);
  $("#sheet-title").textContent = t.title;
  $("#sheet-sub").textContent = t.sub;
  $("#sheet-info").innerHTML = t.body;
  const logBox = $("#sheet-log");
  const nurLesen = fremd() || !state.me?.selbst_eintragen;
  logBox.classList.toggle("hidden", nurLesen);
  if(!nurLesen){ setupChips(day && day.log); if(forceLog) logBox.classList.remove("hidden"); else logBox.classList.add("hidden"); }
  $("#sheet").classList.remove("hidden"); $("#sheet-backdrop").classList.remove("hidden");
}
/* Eigener Tageseintrag als kurze Zusammenfassung (nur eigene Daten kommen mit) */
function eintragText(l){
  const teile = [];
  if(l.temp) teile.push(`🌡️ ${String(l.temp).replace(".", ",")} °C`);
  if(l.lh) teile.push(`LH ${esc(l.lh)}`);
  if(l.schleim) teile.push(`Schleim ${esc(l.schleim)}`);
  if(l.symptoms && l.symptoms.length) teile.push(l.symptoms.map(esc).join(", "));
  if(l.mood) teile.push(esc(l.mood));
  if(l.energy) teile.push("⚡".repeat(l.energy));
  let h = teile.length ? `<p class="sub">📝 ${teile.join(" · ")}</p>` : "";
  if(l.note) h += `<p class="sub">„${esc(l.note)}“</p>`;
  return h;
}
function dayText(day){
  const map = {
    menstrual:"Der Körper löst die Schleimhaut ab — Eisen- und wärmebedürftig. Sanfte Bewegung, viel Wasser, früh schlafen.",
    follikular:"Östrogen steigt: der beste Ort für Sport, Lernen und neue Projekte. Du darfst dich fordern!",
    fertile:"Gute Bedingungen für eine Schwangerschaft — der Zervixschleim wird klar und spinnbar wie rohes Eiweiß, Spermien überleben bis zu 5 Tage.",
    ovulation:"Eisprung-Zeit: das Ei hat ~12–24 h Leben. Energie & Selbstbewusstsein auf Peak.",
    lueal:"Progesteron baut die Schleimhaut auf. Heißhunger ist legitim — Protein + Komplexe Kohlenhydrate halten stabil.",
    pms:"Hormonabfall: Reizbarkeit, Spannungsgefühl, Müdigkeit möglich. Kuschelkurs mit dir selbst."};
  return map[day.phase]||"";
}
function closeSheet(){ $("#sheet").classList.add("hidden"); $("#sheet-backdrop").classList.add("hidden"); }
$("#sheet-backdrop").addEventListener("click", closeSheet);
function setupChips(existing){
  const sel = {syms:new Set(existing?existing.symptoms:[]), mood: existing?existing.mood:"", energy: existing?existing.energy:0,
               note: existing?existing.note||"":""};
  const mk = (arr, store, cur) => arr.map(x=>`<button class="chip${(cur===x||(store&&store.has&&store.has(x)))?' on':''}" data-v="${x}">${x}</button>`).join("");
  $("#sym-chips").innerHTML = SYMPTOME.map(s=>`<button class="chip${sel.syms.has(s)?" on":""}" data-sym="${s}">${s}</button>`).join("");
  $("#mood-chips").innerHTML = STIMMUNGEN.map(s=>`<button class="chip${sel.mood===s?" on":""}" data-mood="${s}">${s}</button>`).join("");
  $("#energy-row").innerHTML = [1,2,3,4,5].map(n=>`<button class="chip${sel.energy===n?" on":""}" data-energy="${n}">${"⚡".repeat(n)}</button>`).join("");
  $("#log-note").value = sel.note;
  sel.lh = existing?.lh || ""; sel.schleim = existing?.schleim || "";
  $("#log-temp").value = existing?.temp ?? "";
  const wahl = (box, liste, key) => {
    $(box).innerHTML = liste.map(s=>`<button class="chip${sel[key]===s?" on":""}" data-w="${s}">${s}</button>`).join("");
    $(box).onclick = e=>{ const b=e.target.closest("[data-w]"); if(!b) return;
      sel[key] = sel[key]===b.dataset.w ? "" : b.dataset.w;
      $$(box+" .chip").forEach(c=>c.classList.toggle("on", c.dataset.w===sel[key])); };
  };
  wahl("#lh-chips", LH, "lh"); wahl("#schleim-chips", SCHLEIM, "schleim");
  $("#sym-chips").onclick = e=>{ const b=e.target.closest("[data-sym]"); if(!b) return;
    const v=b.dataset.sym; sel.syms.has(v)?sel.syms.delete(v):sel.syms.add(v); b.classList.toggle("on"); };
  $("#mood-chips").onclick = e=>{ const b=e.target.closest("[data-mood]"); if(!b) return;
    sel.mood = sel.mood===b.dataset.mood?"":b.dataset.mood;
    $$("#mood-chips .chip").forEach(c=>c.classList.toggle("on", c.dataset.mood===sel.mood)); };
  $("#energy-row").onclick = e=>{ const b=e.target.closest("[data-energy]"); if(!b) return;
    sel.energy = sel.energy===+b.dataset.energy?0:+b.dataset.energy;
    $$("#energy-row .chip").forEach(c=>c.classList.toggle("on", +c.dataset.energy===sel.energy)); };
  $("#log-save").onclick = async ()=>{
    try{ await api("/api/log",{body:{date:state.sheetDate, symptoms:[...sel.syms], mood:sel.mood,
        energy:sel.energy||null, note:$("#log-note").value,
        temp:$("#log-temp").value || null, lh:sel.lh || null, schleim:sel.schleim || null}});
      toast("Tag gespeichert 🗸"); closeSheet();
      if(state.view==="calendar") loadCalendar(); if(state.view==="home") loadToday();
    }catch(e){ toast(e.message); }
  };
}

/* ---------- Statistik ---------- */
async function loadStats(){
  if(state.me && !state.me.selbst_eintragen && !fremd()){
    $("#stats-summary").innerHTML = `<p class="sub">Noch niemand teilt einen Zyklus mit dir.</p>`;
    $("#stats-bars").innerHTML = ""; $("#stats-extra").innerHTML = ""; zeichneKurve(null); return;
  }
  let s; try{ s = await api(vq("/api/stats")); }catch(e){ return toast(e.message); }
  const box = $("#stats-summary");
  if(!s.laengen || !s.laengen.length){
    box.innerHTML = `<p class="sub">Noch keine abgeschlossenen Zyklen. Sobald die zweite Periode gestartet ist, erscheinen hier Länge, Schwankung &amp; Rhythmus.</p>`;
    $("#stats-bars").innerHTML = ""; $("#stats-extra").innerHTML = ""; zeichneKurve(s.kurve); return;
  }
  box.innerHTML = `
    <div class="kv"><span>Zyklen dokumentiert</span><span>${s.zyklen}</span></div>
    <div class="kv"><span>Ø Länge</span><span>${komma(s.mittel)} Tage</span></div>
    <div class="kv"><span>Spanne</span><span>${s.min}–${s.max} Tage</span></div>
    <div class="kv"><span>Ø Blutungsdauer</span><span>${komma(s.dauer_mittel)} Tage</span></div>
    <div class="kv"><span>Gelbkörperphase</span><span>${s.luteal_genutzt} Tage ${s.luteal_gemessen ? `(gemessen, ${s.luteal_gemessen} ${s.luteal_gemessen===1?"Zyklus":"Zyklen"})` : "(Annahme)"}</span></div>
    <div class="kv"><span>Eisprung-Unsicherheit</span><span>± ${s.eisprung_unsicher} ${s.eisprung_unsicher===1?"Tag":"Tage"}</span></div>
    <div class="kv"><span>Fruchtbares Fenster</span><span>ca. ${s.fenster_tage} Tage, ${s.hoch_tage} davon sehr fruchtbar</span></div>
    <div class="kv"><span>Rhythmus</span><span>${s.regelmaessig?`<span class="regel-badge regel-${s.regelmaessig}">${{gut:"👍 regelmäßig",mittel:"◐ leicht schwankend",schwankend:"〰 unregelmäßig"}[s.regelmaessig]}</span>`:"—"}</span></div>`;
  const mx = Math.max(...s.laengen, 40), mn = Math.min(...s.laengen, 20);
  $("#stats-bars").innerHTML = s.laengen.map(l=>
    `<div class="bar"><b>${l}</b><i style="height:${Math.round((l-mn)/(mx-mn||1)*70+22)}%"></i><small>${l}T</small></div>`).join("");
  $("#stats-extra").innerHTML = `
    <p class="sub">💡 Der Ø-Wert deiner letzten Zyklen (${s.genutzt} T) ersetzt automatisch die Voreinstellung ${s.einstellungen.avg_cycle} T für alle Berechnungen — deshalb werden die Prognosen mit jedem Zyklus genauer.</p>
    ${s.ausreisser ? `<p class="sub">✂️ ${s.ausreisser} ungewöhnlich ${s.ausreisser===1?"langer Zyklus":"lange Zyklen"} nicht mitgerechnet — vielleicht eine vergessene Periode? Im Profil nachtragen.</p>` : ""}
    ${s.auffaellig.length ? `<div class="hinweis">🩺 Auffällig: ${s.auffaellig.join(", ")}. Das sollte man gynäkologisch abklären lassen.</div>` : ""}
    <p class="sub">🎯 Je regelmäßiger deine Zyklen, desto schmaler das fruchtbare Fenster: Die App rechnet die Schwankung deiner letzten Zyklen ein und markiert nur die Tage als „sehr fruchtbar“, an denen der Eisprung auch bei Abweichung am wahrscheinlichsten Folgen hat.</p>
    ${s.regelmaessig==="schwankend" ? `<div class="hinweis">〰 Deine Zyklen schwanken über 4+ Tage. Das ist oft normal (Stress, Sport, Schlaf) — bei dauerhaft starken Schwankungen oder Ausbleiben: gynäkologische Abklärung ist schlau.</div>` : ""}
    <p class="sub">🌙 Faustformel deines Körpers: Eisprung immer ca. <b>${s.luteal_genutzt} Tage vor</b> der nächsten Periode — nicht „Mitte Zyklus“.</p>`;
  zeichneKurve(s.kurve);
}
/* Basaltemperatur des laufenden Zyklus: Linie, LH-positiv (LH) und fruchtbarer Schleim (💧), Eisprung */
function zeichneKurve(k){
  $("#kurve-card").classList.toggle("hidden", !k);
  if(!k) return;
  const temps = k.punkte.filter(p=>p.temp).map(p=>p.temp);
  const L = Math.max(k.laenge || 28, ...k.punkte.map(p=>p.cd));
  const W = 320, H = 170, l = 34, r = 8, o = 16, u = 22;
  const lo = Math.floor((Math.min(36.2, ...temps) - .1) * 10) / 10, hi = Math.ceil((Math.max(36.9, ...temps) + .1) * 10) / 10;
  const x = cd => l + (cd - 1) / Math.max(1, L - 1) * (W - l - r);
  const y = v => o + (hi - v) / (hi - lo) * (H - o - u);
  let s = `<svg viewBox="0 0 ${W} ${H}" class="kurve" role="img" aria-label="Temperaturkurve">`;
  for(let v = lo; v <= hi + 1e-9; v += .1){
    const gy = y(v).toFixed(1), gross = Math.round(v*10) % 2 === 0;
    s += `<line class="gitter" x1="${l}" x2="${W-r}" y1="${gy}" y2="${gy}"/>`;
    if(gross) s += `<text x="${l-4}" y="${+gy+3}" text-anchor="end">${v.toFixed(1).replace(".", ",")}</text>`;
  }
  for(let cd = 1; cd <= L; cd += 7) s += `<text x="${x(cd).toFixed(1)}" y="${H-6}" text-anchor="middle">${cd}</text>`;
  if(k.eisprung){
    const ocd = Math.round((new Date(k.eisprung+"T12:00:00") - new Date(k.beginn+"T12:00:00")) / 864e5) + 1;
    if(ocd >= 1 && ocd <= L) s += `<line class="ov" x1="${x(ocd).toFixed(1)}" x2="${x(ocd).toFixed(1)}" y1="${o}" y2="${H-u}"${k.quelle?' style="stroke-dasharray:none"':""}/>`;
  }
  const mt = k.punkte.filter(p=>p.temp);
  if(mt.length) s += `<polyline class="linie" points="${mt.map(p=>`${x(p.cd).toFixed(1)},${y(p.temp).toFixed(1)}`).join(" ")}"/>`;
  mt.forEach(p=> s += `<circle cx="${x(p.cd).toFixed(1)}" cy="${y(p.temp).toFixed(1)}" r="2.8" fill="#ff7aa2"/>`);
  k.punkte.forEach(p=>{
    if(p.lh==="positiv") s += `<text x="${x(p.cd).toFixed(1)}" y="${o-4}" text-anchor="middle" style="fill:#2dd4bf;font-weight:700">LH</text>`;
    if(p.schleim==="spinnbar" || p.schleim==="wässrig") s += `<text x="${x(p.cd).toFixed(1)}" y="${H-u-3}" text-anchor="middle">💧</text>`;
  });
  $("#kurve").innerHTML = s + "</svg>";
  $("#kurve-text").textContent = k.quelle
    ? `Eisprung bestätigt (${k.quelle}) um den ${fmtKurz(k.eisprung)} — gelbe Linie. Zahlen unten = Zyklustag.`
    : "Noch kein Eisprung bestätigt (gestrichelt = Schätzung). Täglich vor dem Aufstehen messen: nach drei höheren Werten erkennt die App den Anstieg.";
}

/* ---------- Profil ---------- */
async function loadProfile(){
  let me; try{ me = await api("/api/me"); }catch(e){ return toast(e.message); }
  state.me = me;
  // Das Profil zeigt immer die EIGENEN Daten, auch wenn oben gerade ein fremder Zyklus gewählt ist
  const isOwner = me.selbst_eintragen;
  $("#card-settings").classList.toggle("hidden", !isOwner);
  ["#card-ziel","#card-schwanger"].forEach(s=>$(s).classList.toggle("hidden", !isOwner));
  $$("#ziel-chips .chip").forEach(c=>c.classList.toggle("on", c.dataset.ziel===(me.settings.ziel||"beobachten")));
  const sws = me.settings.schwanger_seit;
  $("#sw-stand").textContent = sws ? `Eingetragen — letzte Periode vor der Schwangerschaft: ${fmtDE(sws)}.`
    : "Nicht eingetragen. Nach einem positiven Test hier (oder auf „Heute“) eintragen.";
  $("#sw-an-box").classList.toggle("hidden", !!sws); $("#sw-aus").classList.toggle("hidden", !sws);
  if(!sws) $("#sw-seit").value = state.today?.letzter_beginn || "";
  $("#konto-loeschen").classList.toggle("hidden", me.user.role === "admin");
  $("#del-box").classList.add("hidden");
  loadPush();
  $("#card-history").classList.toggle("hidden", !isOwner);
  $("#fg-neu-box").classList.toggle("hidden", !isOwner);
  $("#fg-nur-lesen").checked = !isOwner;
  $("#fg-link-out").innerHTML = "";
  loadFreigaben();
  /* Admin-Karte */
  const isAdmin = me.user && me.user.role === "admin";
  $("#card-admin").classList.toggle("hidden", !isAdmin);
  if(isAdmin) loadAdmin(); else zeigeZaehler(0);
  if(isOwner){
    const s = me.settings;
    $("#set-cycle").value = s.avg_cycle; $("#set-cycle-out").textContent = s.avg_cycle+" T";
    $("#set-period").value = s.period_len; $("#set-period-out").textContent = s.period_len+" T";
    $("#set-luteal").value = s.luteal; $("#set-luteal-out").textContent = s.luteal+" T";
  }
  let st; try{ st = await api("/api/stats"); }catch(e){ st=null; }
  await loadHistory(st);
  const used = $("#set-used");
  if(used && isOwner && st){
    used.textContent = (st.aus_echten
      ? `Aktuell genutzt: Ø ${st.genutzt} Tage — automatisch aus deinen letzten echten Zyklen berechnet.`
      : (st.zyklen ? `Aktuell genutzt: ${st.genutzt} Tage. Noch zu wenige echte Zyklen für eine Automatik — trag 2–3 Perioden nach, dann rechnet die App selbst.`
                   : `Aktuell genutzt: ${st.genutzt} Tage (Standardwert). Noch keine Perioden eingetragen — nach 2–3 Einträgen rechnet die App automatisch.`)) +
      ` Periodendauer: ${st.periode_genutzt} Tage` + (st.periode_gelernt ? " (aus deinen Einträgen)." : " (Regler).");
  }
}
async function loadHistory(st){
  const isOwner = state.me && state.me.selbst_eintragen;
  const hist = $("#history-list"); hist.innerHTML = "";
  if(st && st.zyklen) hist.innerHTML = `<div class="kv"><span><b>${st.zyklen} Zyklen</b> dokumentiert</span><span>Ø ${komma(st.mittel)} T</span></div>`;
  let per = [];
  try{ const r = await api("/api/periods"); per = r.perioden || []; }catch(e){}
  if(!per.length){ hist.insertAdjacentHTML("beforeend", `<p class="sub">Noch nichts dokumentiert.</p>`); }
  else{
    hist.insertAdjacentHTML("beforeend", per.map(p=>
      `<div class="kv"><span>🩸 ${fmtDE(p.start)}${p.end ? " – " + fmtDE(p.end) : " – <b>läuft</b>"}</span>` +
      (isOwner ? `<span><button class="mini" data-hedit="${p.start}" data-hend="${p.end||""}">✏️</button> ` +
                  `<button class="mini" data-hdel="${p.start}">✕</button></span>` : ``) + `</div>`).join(""));
    hist.querySelectorAll("[data-hdel]").forEach(b => b.onclick = async ()=>{
      if(!confirm("Diese Periode wirklich löschen?")) return;
      try{ await api("/api/period?start="+encodeURIComponent(b.dataset.hdel), {method:"DELETE", body:{}});
        toast("Periode gelöscht 🔮"); await Promise.all([reloadHistory(), loadToday()]); }catch(e){ toast(e.message); }
    });
    hist.querySelectorAll("[data-hedit]").forEach(b => b.onclick = ()=>{
      $("#hist-start").value = b.dataset.hedit; $("#hist-end").value = b.dataset.hend || "";
      $("#hist-edit").classList.remove("hidden"); $("#hist-start").scrollIntoView({block:"center"});
    });
  }
  $("#hist-edit").classList.toggle("hidden", !isOwner && !$("#hist-start").value);
}
async function reloadHistory(){
  let st; try{ st = await api("/api/stats"); }catch(e){ st=null; }
  await loadHistory(st);
}
$("#hist-save").addEventListener("click", async ()=>{
  const s = $("#hist-start").value;
  if(!s) return toast("Beginn auswählen");
  const e = $("#hist-end").value || null;
  try{
    await api("/api/period",{body:{start:s, end:e}});
    $("#hist-start").value = ""; $("#hist-end").value = "";
    toast(e ? "Periode gespeichert 🔮" : "Beginn gespeichert 🔮");
    await Promise.all([reloadHistory(), loadToday()]);
  }catch(err){ toast(err.message); }
});
/* ---------- Freigaben ---------- */
async function loadFreigaben(){
  let d; try{ d = await api("/api/freigaben"); }catch(e){ return toast(e.message); }
  const meine = $("#fg-meine");
  meine.innerHTML = d.meine.length ? d.meine.map(p=>
    `<div class="kv fg-row"><span>👁 <b>${esc(p.display_name)}</b> <small style="opacity:.6">seit ${fmtTs(p.seit)}</small></span>` +
    `<span><button class="mini" data-fgwer="${p.id}" data-name="${esc(p.display_name)}" title="Freigabe zurücknehmen">✕</button></span></div>`).join("")
    : `<p class="sub">Niemand — dein Zyklus ist privat.</p>`;
  $("#fg-offen").innerHTML = d.offen.map(l=>
    `<div class="invite-row"><span style="flex:1">🔗 Offener Link${l.fuer ? " für <b>" + esc(l.fuer) + "</b>" : ""} · gültig bis ${fmtTs(l.expires)}</span>` +
    `<button class="chip" data-fglink="${l.id}" title="Link zurückziehen">✕</button></div>`).join("");
  $("#fg-sichtbar").innerHTML = d.sichtbar.length ? d.sichtbar.map(p=>
    `<div class="kv fg-row"><span>👁 <b>${esc(p.display_name)}</b> <small style="opacity:.6">seit ${fmtTs(p.seit)}</small></span>` +
    `<span><button class="mini" data-fgvon="${p.id}" data-name="${esc(p.display_name)}" title="Nicht mehr ansehen">✕</button></span></div>`).join("")
    : `<p class="sub">Keine — wer dir einen Freigabe-Link schickt, erscheint hier.</p>`;
  meine.querySelectorAll("[data-fgwer]").forEach(b=>b.onclick=async ()=>{
    if(!confirm(`Freigabe für „${b.dataset.name}“ zurücknehmen?\n${b.dataset.name} sieht deinen Zyklus dann sofort nicht mehr.`)) return;
    try{ await api("/api/freigabe?wer="+b.dataset.fgwer, {method:"DELETE", body:{}}); toast("Freigabe zurückgenommen"); loadFreigaben(); }
    catch(e){ toast(e.message); }
  });
  $("#fg-offen").querySelectorAll("[data-fglink]").forEach(b=>b.onclick=async ()=>{
    try{ await api("/api/freigabe/link?id="+b.dataset.fglink, {method:"DELETE", body:{}}); toast("Link zurückgezogen — er funktioniert nicht mehr"); loadFreigaben(); }
    catch(e){ toast(e.message); }
  });
  $("#fg-sichtbar").querySelectorAll("[data-fgvon]").forEach(b=>b.onclick=async ()=>{
    if(!confirm(`Den Zyklus von „${b.dataset.name}“ nicht mehr ansehen?\nZum erneuten Ansehen braucht es einen neuen Link.`)) return;
    try{ await api("/api/freigabe?von="+b.dataset.fgvon, {method:"DELETE", body:{}});
      if(state.von === +b.dataset.fgvon) waehle(null);
      state.me = await api("/api/me"); toast("Erledigt"); loadFreigaben(); }
    catch(e){ toast(e.message); }
  });
}
$("#fg-neu").addEventListener("click", async ()=>{
  let r; try{ r = await api("/api/freigabe/link", {body:{fuer:$("#fg-fuer").value}}); }catch(e){ return toast(e.message); }
  const link = location.origin + ROOT + "?freigabe=" + r.token;
  $("#fg-fuer").value = "";
  $("#fg-link-out").innerHTML = `<div class="invite-row"><code class="invite-link">${esc(link)}</code>
      <button class="chip" id="fg-copy" title="Kopieren">📋</button>${navigator.share ? `<button class="chip" id="fg-share" title="Teilen">📤</button>` : ""}</div>
    <p class="hint">Gilt bis ${fmtTs(r.expires)} und nur für <b>eine</b> Person. Nur jetzt sichtbar — geht er verloren:
      zurückziehen und neu erstellen. Wer annimmt, sieht deinen Zyklus (ohne Notizen und Symptome) und kann nichts ändern.</p>`;
  $("#fg-copy").onclick = ()=>{ navigator.clipboard?.writeText(link); toast("Link kopiert — weiterschicken 💜"); };
  const sh = $("#fg-share");
  if(sh) sh.onclick = ()=> navigator.share({title:"Zyklus-Freigabe", url:link}).catch(()=>{});
  loadFreigaben();
});
$("#fg-nur-lesen").addEventListener("change", async e=>{
  const nurLesen = e.target.checked;
  if(nurLesen && !confirm("Eigenen Zyklus ausblenden? Deine bisherigen Einträge bleiben gespeichert, " +
                          "und wer deinen Zyklus sehen darf, sieht ihn weiter.")){ e.target.checked = false; return; }
  try{ await api("/api/settings", {body:{selbst_eintragen:!nurLesen}});
    if(!nurLesen && state.von != null) waehle(null);
    toast(nurLesen ? "Nur noch mitlesen 👁" : "Eigener Zyklus wieder da 🌙");
    await loadProfile();
    if(nurLesen && state.von == null && state.me.sichtbar.length) waehle(state.me.sichtbar[0].id);
  }catch(err){ e.target.checked = !nurLesen; toast(err.message); }
});
["#set-cycle|#set-cycle-out| T","#set-period|#set-period-out| T","#set-luteal|#set-luteal-out| T"].forEach(spec=>{
  const [id,out,suf] = spec.split("|");
  $(id).addEventListener("input", ()=> $(out).textContent = $(id).value + suf);
});
$("#set-save").addEventListener("click", async ()=>{
  try{ await api("/api/settings",{body:{avg_cycle:+$("#set-cycle").value, period_len:+$("#set-period").value, luteal:+$("#set-luteal").value}});
    toast("Gespeichert ⚙️"); }catch(e){ toast(e.message); }
});

/* ---------- Ziel, Schwangerschaft ---------- */
$("#ziel-chips").addEventListener("click", async e=>{
  const b = e.target.closest("[data-ziel]"); if(!b) return;
  try{ await api("/api/settings", {body:{ziel:b.dataset.ziel}});
    $$("#ziel-chips .chip").forEach(c=>c.classList.toggle("on", c===b)); toast("Ziel gespeichert 🎯"); }
  catch(err){ toast(err.message); }
});
$("#sw-an").addEventListener("click", async ()=>{
  try{ await api("/api/schwanger", {body:{an:true, seit:$("#sw-seit").value || null}}); toast("Eingetragen 💜"); loadProfile(); }
  catch(e){ toast(e.message); }
});
$("#sw-aus").addEventListener("click", async ()=>{
  if(!confirm("Schwangerschaftsmodus beenden? Danach rechnet die App wieder mit Zyklen — " +
              "trag die nächste Periode ein, sobald sie kommt.")) return;
  try{ await api("/api/schwanger", {body:{an:false}}); toast("Beendet"); loadProfile(); }catch(e){ toast(e.message); }
});

/* ---------- Erinnerungen (Web-Push) ---------- */
const b64zuBytes = s => { const b = atob((s + "=".repeat((4 - s.length % 4) % 4)).replace(/-/g,"+").replace(/_/g,"/"));
  return Uint8Array.from(b, c => c.charCodeAt(0)); };
async function loadPush(){
  const stand = $("#push-stand"), an = $("#push-an"), aus = $("#push-aus"), einst = $("#push-einst");
  [an, aus, einst].forEach(e=>e.classList.add("hidden"));
  let p; try{ p = await api("/api/push"); }catch(e){ stand.textContent = e.message; return; }
  state.push = p;
  if(!("serviceWorker" in navigator && "PushManager" in window && "Notification" in window)){
    stand.textContent = "Dieser Browser kann keine Mitteilungen empfangen (auf dem iPhone nur als installierte App)."; return; }
  if(!p.key){ stand.textContent = "Der Erinnerungsdienst ist auf dem Server noch nicht eingerichtet."; return; }
  let sub = null; try{ sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription(); }catch{}
  const hier = !!sub && p.abos.includes(sub.endpoint);
  const andere = p.abos.length - (hier ? 1 : 0);
  stand.textContent = (hier ? "Auf diesem Gerät aktiv" : "Auf diesem Gerät aus") +
    (andere ? ` · auf ${andere} ${andere===1?"weiterem Gerät":"weiteren Geräten"} aktiv` : "") + "." +
    (Notification.permission === "denied" ? " Mitteilungen sind für diese Seite im Browser gesperrt." : "");
  an.classList.toggle("hidden", hier); aus.classList.toggle("hidden", !hier);
  einst.classList.toggle("hidden", !p.abos.length);
  $$("[data-pe]").forEach(c=>c.checked = !!p.einst[c.dataset.pe]);
  $("#pe-anfragen").classList.toggle("hidden", state.me?.user?.role !== "admin");
  $$("[data-pu]").forEach(i=>i.value = p.einst[i.dataset.pu]);
  uhrenAbgleichen();
}
$("#push-an").addEventListener("click", async ()=>{
  try{
    if(await Notification.requestPermission() !== "granted") return toast("Mitteilungen wurden nicht erlaubt");
    const reg = await navigator.serviceWorker.ready;
    const alt = await reg.pushManager.getSubscription();
    if(alt) await alt.unsubscribe();               // altes Abo (z. B. anderer Schlüssel) ersetzen
    const sub = await reg.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:b64zuBytes(state.push.key)});
    await api("/api/push/abo", {body:sub.toJSON()});
    toast("Erinnerungen aktiv 🔔"); loadPush();
  }catch(e){ toast("Aktivieren fehlgeschlagen: " + e.message); }
});
$("#push-aus").addEventListener("click", async ()=>{
  try{
    const sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription();
    if(sub){ await api("/api/push/abo", {method:"DELETE", body:{endpoint:sub.endpoint}}); await sub.unsubscribe(); }
    toast("Auf diesem Gerät abgeschaltet"); loadPush();
  }catch(e){ toast(e.message); }
});
/* Uhrzeit nur bedienbar, wenn die Erinnerung angehakt ist */
function uhrenAbgleichen(){
  $$(".pe-zeile").forEach(z=>{ const an = z.querySelector("[data-pe]").checked;
    const u = z.querySelector("[data-pu]"); u.disabled = !an; });
}
$("#push-einst").addEventListener("change", e=>{ if(e.target.matches("[data-pe]")) uhrenAbgleichen(); });
$("#push-save").addEventListener("click", async ()=>{
  const body = {};
  $$("[data-pe]").forEach(c=>body[c.dataset.pe] = c.checked);
  $$("[data-pu]").forEach(i=>{ if(i.value) body[i.dataset.pu] = i.value; });
  try{ await api("/api/push/einst", {body}); toast("Gespeichert 🔔"); }catch(e){ toast(e.message); }
});
$("#push-test").addEventListener("click", async ()=>{
  try{ await api("/api/push/test", {body:{}}); toast("Testnachricht ist unterwegs — kommt in wenigen Sekunden"); }
  catch(e){ toast(e.message); }
});

/* ---------- Meine Daten ---------- */
$("#exp-bericht").addEventListener("click", ()=> window.open(ROOT + "api/export/bericht", "_blank", "noopener"));
$("#exp-csv").addEventListener("click", ()=>{ location.href = ROOT + "api/export/csv"; });
$("#exp-json").addEventListener("click", ()=>{ location.href = ROOT + "api/export/json"; });
$("#konto-loeschen").addEventListener("click", ()=>{ $("#del-box").classList.toggle("hidden"); $("#del-pw").focus(); });
$("#del-ok").addEventListener("click", async ()=>{
  if(!confirm("Wirklich ALLES löschen? Das lässt sich nicht rückgängig machen.")) return;
  try{ await api("/api/me", {method:"DELETE", body:{passwort:$("#del-pw").value}});
    try{ const sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription(); if(sub) await sub.unsubscribe(); }catch{}
    alert("Dein Konto ist gelöscht."); location.href = ROOT;
  }catch(e){ toast(e.message); }
});

/* ---------- Passwort ändern ---------- */
$("#pw-save").addEventListener("click", async ()=>{
  const alt=$("#pw-old").value, neu=$("#pw-new").value, neu2=$("#pw-new2").value;
  if(!alt) return toast("Aktuelles Passwort eingeben");
  if(neu.length<8) return toast("Neues Passwort: mind. 8 Zeichen");
  if(neu!==neu2) return toast("Die neuen Passwörter stimmen nicht überein");
  try{
    await api("/api/password",{body:{alt, neu, neu2}});
    $("#pw-old").value=""; $("#pw-new").value=""; $("#pw-new2").value="";
    toast("Passwort geändert 🔑");
  }catch(e){ toast(e.message); }
});

/* ---------- Admin: Einladungslinks ---------- */
async function loadAnfragen(){
  let a; try{ a = (await api("/api/admin/anfragen")).anfragen; }catch(e){ return toast(e.message); }
  zeigeZaehler(a.length);
  const box = $("#adm-anfragen");
  box.innerHTML = a.length ? a.map(x=>`<div class="anfrage">
      <div><b>${esc(x.display_name)}</b> <small style="opacity:.6">@${esc(x.username)} · ${fmtTs(x.created)}</small></div>
      ${x.nachricht ? `<p class="sub" style="margin:4px 0 0">„${esc(x.nachricht)}“</p>` : ""}
      <div class="knoepfe"><button class="btn primary" data-anf="${x.id}" data-ja="1">✓ Annehmen</button>
        <button class="btn ghost danger" data-anf="${x.id}" data-name="${esc(x.display_name)}">✕ Ablehnen</button></div></div>`).join("")
    : `<p class="sub">Keine offenen Anfragen.</p>`;
  box.querySelectorAll("[data-anf]").forEach(b=>b.onclick=async ()=>{
    const ja = !!b.dataset.ja;
    if(!ja && !confirm(`Anfrage von „${b.dataset.name}“ ablehnen? Die Angaben werden gelöscht.`)) return;
    try{ await api("/api/admin/anfrage", {body:{id:+b.dataset.anf, annehmen:ja}});
      toast(ja ? "Angenommen — das Konto kann sich jetzt anmelden ✨" : "Abgelehnt"); loadAdmin(); }
    catch(e){ toast(e.message); }
  });
}
async function loadAdmin(){
  loadAnfragen();
  let d; try{ d = await api("/api/admin/invites"); }catch(e){ return toast(e.message); }
  const box = $("#adm-invites");
  if(!d.einladungen.length){ box.innerHTML = `<p class="sub">Noch keine Einladungen erzeugt.</p>`; }
  else box.innerHTML = d.einladungen.map(i=>{
    const link = einladungsLink(i.code);
    if(i.used_at) return `<div class="invite-row used"><b>${esc(i.code)}</b> · benutzt von ${esc(i.benutzt_von||"gelöschtem Konto")}</div>`;
    if(Date.now()/1000 - i.created > 30*86400) return `<div class="invite-row used"><b>${esc(i.code)}</b> · abgelaufen</div>`;
    return `<div class="invite-row"><code class="invite-link">${esc(link)}</code>
      <button class="chip" data-copy="${esc(link)}">📋</button>
      <button class="chip" data-rev="${esc(i.code)}">✕</button></div>`;
  }).join("");
  box.querySelectorAll("[data-copy]").forEach(b=>b.onclick=()=>{
    navigator.clipboard?.writeText(b.dataset.copy); toast("Link kopiert — weiterschicken! 💜"); });
  box.querySelectorAll("[data-rev]").forEach(b=>b.onclick=async ()=>{
    try{ await api("/api/admin/invite?code="+encodeURIComponent(b.dataset.rev),{method:"DELETE",body:{}}); loadAdmin(); }
    catch(e){ toast(e.message); } });
  $("#adm-users").innerHTML = d.benutzer.map(u=>
    `<div class="kv"><span>${esc(u.display_name)} <small style="opacity:.6">@${esc(u.username)}</small></span><span>${u.role==="admin"?"🛡 Admin":
      `Mitglied <button class="mini" data-udel="${esc(u.username)}" title="Benutzer löschen">✕</button>`}</span></div>`).join("");
  $("#adm-users").querySelectorAll("[data-udel]").forEach(b=>b.onclick=async ()=>{
    const name = b.dataset.udel;
    const eingabe = prompt(`Benutzer „${name}“ mit ALLEN Daten löschen (Perioden, Notizen, Verknüpfung)?\n` +
                           `Das lässt sich nicht rückgängig machen.\n\nZum Bestätigen den Benutzernamen eintippen:`);
    if(eingabe === null) return;
    if(eingabe.trim().toLowerCase() !== name) return toast("Name stimmt nicht — nichts gelöscht");
    try{ await api("/api/admin/user?username="+encodeURIComponent(name),{method:"DELETE",body:{}});
      toast(`„${name}“ gelöscht`); loadAdmin(); }catch(e){ toast(e.message); }
  });
}
$("#adm-new").addEventListener("click", async ()=>{
  try{ const r = await api("/api/admin/invite",{body:{}});
    const link = einladungsLink(r.code);
    navigator.clipboard?.writeText(link);
    toast("Link kopiert: " + link); loadAdmin();
  }catch(e){ toast(e.message); }
});
const bk = $("#adm-backup");
if(bk) bk.onclick = ()=>{ toast("Backup wird geladen …"); location.href = ROOT + "api/admin/backup"; };

/* ---------- Start ---------- */
setupCalHead();
boot();
if("serviceWorker" in navigator) navigator.serviceWorker.register(ROOT + "sw.js", {scope: ROOT}).catch(()=>{});

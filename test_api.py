#!/usr/bin/env python3
"""End-to-End-API-Test der Zyklus-PWA.

  python3 test_api.py      startet einen eigenen Server mit frischer Datenbank in einem
                           Wegwerf-Ordner und räumt danach auf (Ihre Daten bleiben unberührt)
  ZYKLUS_TEST_URL=http://127.0.0.1:8902 ZYKLUS_TEST_PW=… python3 test_api.py
                           prüft einen schon laufenden Server mit FRISCHER Datenbank (Admin „admin“)
"""
import json, os, urllib.request, urllib.error, datetime, sys, http.cookiejar
import atexit, secrets, shutil, socket, subprocess, tempfile, time

FAILS = []

def eigener_server():
    """Server auf freiem Port mit Wegwerf-Datenbank starten → (Adresse, Admin-Passwort)."""
    ordner = tempfile.mkdtemp(prefix="zyklus-test-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    pw = secrets.token_urlsafe(16)
    env = {**os.environ, "ZYKLUS_DB": os.path.join(ordner, "test.db"), "ZYKLUS_ADMIN_PASS": pw, "ZYKLUS_PROXY": ""}
    proc = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"),
                             "--host", "127.0.0.1", "--port", str(port)],
                            env=env, stdout=subprocess.DEVNULL, stderr=open(os.path.join(ordner, "server.log"), "w"))
    def aufraeumen():
        proc.terminate(); proc.wait(5); shutil.rmtree(ordner, ignore_errors=True)
    atexit.register(aufraeumen)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    else:
        sys.exit("Testserver startet nicht:\n" + open(os.path.join(ordner, "server.log")).read())
    return f"http://127.0.0.1:{port}", pw

if os.environ.get("ZYKLUS_TEST_URL"):
    BASE, ADMIN_PW = os.environ["ZYKLUS_TEST_URL"].rstrip("/"), os.environ["ZYKLUS_TEST_PW"]
else:
    BASE, ADMIN_PW = eigener_server()

def mk():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def call(op, path, method=None, body=None, expect=None, label=""):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Content-Type": "application/json", "X-Requested-With": "zyklus-app"})
    try:
        with op.open(req, timeout=10) as r:
            code, payload = r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        code, payload = e.code, json.loads(e.read().decode() or "{}")
    except Exception as e:
        FAILS.append(f"{label} {path}: {e}"); print(f"FAIL {label} {path}: {e}"); return None
    if expect is not None and code not in (expect if isinstance(expect, (list, tuple)) else [expect]):
        FAILS.append(f"{label} {path}: HTTP {code} erwartet {expect} -> {payload}")
        print(f"FAIL {label} {path}: HTTP {code} erwartet {expect} -> {payload}")
    else:
        print(f"ok   {label} {path} [{code}]")
    return payload

today = datetime.date.today()
def d(n): return (today + datetime.timedelta(days=n)).isoformat()

PW1 = "Zyklus" + "sy" + "2026" + "!"          # 13 Zeichen
PW_BAD = "anders" + "12345"

admin = mk()
anna = mk()
ben  = mk()

# 1. Admin-Login (Test-Admin wird beim Server-Start per ENV gesetzt)
call(admin, "/api/login", body={"username": "admin", "password": ADMIN_PW}, expect=200, label="admin-login")

# 2. Admin: Einladungen erzeugen
inv1 = call(admin, "/api/admin/invite", body={}, expect=200, label="invite1")
inv2 = call(admin, "/api/admin/invite", body={}, expect=200, label="invite2")
call(admin, "/api/admin/invites", expect=200, label="invite-list")

# 3. Registrierung nur mit Code
call(anna, "/api/register", body={"code": inv1["code"], "username": "anna",
    "display_name": "Anna", "password": PW1, "password2": PW1},
    expect=200, label="reg-anna")
call(ben, "/api/register", body={"code": inv2["code"], "username": "ben",
    "display_name": "Ben", "password": PW1, "password2": PW1},
    expect=200, label="reg-ben")
inv3 = call(admin, "/api/admin/invite", body={}, expect=200, label="invite3")
dritte = mk()
call(dritte, "/api/register", body={"code": inv3["code"], "username": "hacker",
    "display_name": "Hacker", "password": PW1, "password2": PW1},
    expect=200, label="reg-hacker")
call(mk(), "/api/register", body={"code": inv3["code"], "username": "hacker2",
    "display_name": "Hacker2", "password": PW1, "password2": PW1},
    expect=[404, 409], label="reg-code-wiederverwendung")
call(mk(), "/api/register", body={"code": "", "username": "ohne", "display_name": "Ohne",
    "password": PW1, "password2": PW1}, expect=400, label="reg-ohne-code")
call(mk(), "/api/register", body={"code": inv3["code"], "username": "ungleich",
    "display_name": "Ungleich", "password": PW1, "password2": PW_BAD},
    expect=400, label="reg-pwungleich")

# 4. Invite-Status
call(mk(), "/api/invite-status?code=" + inv1["code"], expect=200, label="invite-status-benutzt")
st = call(mk(), "/api/invite-status?code=" + "FFFF1111", expect=200, label="invite-status-unbekannt")
if st and st.get("gültig"): FAILS.append("invite-status: unbekannter Code als gültig gemeldet")

# 5. Anna: Settings + historische Zyklen + aktuelle Periode
call(anna, "/api/settings", body={"zykluslaenge": 28, "zyklus_min": 26, "zyklus_max": 30,
    "blutungstage": 5, "lutealphase": 14}, expect=200, label="anna-settings")
for i in range(1, 5):
    s = today - datetime.timedelta(days=28 * i + 4)
    call(anna, "/api/period", body={"start": s.isoformat(), "ende": (s + datetime.timedelta(days=4)).isoformat(),
        "starke": "mittel", "kommentar": f"Testzyklus {i}"}, expect=200, label=f"anna-hist-{i}")
call(anna, "/api/period", body={"start": d(-3), "starke": "stark",
    "kommentar": "aktuell"}, expect=200, label="anna-periode")          # läuft noch (kein Ende)

# 6. Logs
call(anna, "/api/log", body={"datum": d(0), "symptome": ["Krämpfe", "Müdigkeit"],
    "stimmung": "🙂 gut", "energie": 3, "kommentar": "Test"}, expect=200, label="anna-log")

# 7. Today für Anna
t = call(anna, "/api/today", expect=200, label="anna-today")
if t:
    if t.get("phase") != "menstrual": FAILS.append(f"phase: {t.get('phase')} statt menstrual")
    if t.get("fruchtbarkeit") not in (0, 1, 2): FAILS.append("fruchtbarkeit fehlt")
    if not t.get("karte") or not t.get("next_period_frueh"): FAILS.append("Zykluskarte/Periodenspanne fehlt")

# 8. Freigaben: mehrfach, gegenseitig, nur lesend, zurücknehmbar
def check(cond, msg):
    if not cond: FAILS.append(msg); print("FAIL " + msg)
    else: print("ok   " + msg)
K = call(anna, "/api/me", expect=200, label="anna-me")["user"]["id"]
A = call(ben, "/api/me", expect=200, label="ben-me")["user"]["id"]
D = call(dritte, "/api/me", expect=200, label="dritte-me")["user"]["id"]
l1 = call(anna, "/api/freigabe/link", body={"fuer": "Ben"}, expect=200, label="fg-link1")
l2 = call(anna, "/api/freigabe/link", body={}, expect=200, label="fg-link2")
call(mk(), "/api/freigabe/status?token=" + l1["token"], expect=401, label="fg-status-anon")
s1 = call(ben, "/api/freigabe/status?token=" + l1["token"], expect=200, label="fg-status")
check(s1.get("gültig") and s1.get("von") == "Anna", "fg-status zeigt Anna")
check(call(anna, "/api/freigabe/status?token=" + l1["token"], expect=200, label="fg-status-eigen").get("eigener"),
      "fg-status erkennt eigenen Link")
call(anna, "/api/freigabe/annehmen", body={"token": l1["token"]}, expect=409, label="fg-eigenen-annehmen")
call(ben, "/api/freigabe/annehmen", body={"token": l1["token"]}, expect=200, label="fg-annehmen")
call(dritte, "/api/freigabe/annehmen", body={"token": l1["token"]}, expect=410, label="fg-link-verbraucht")
call(ben, "/api/freigabe/annehmen", body={"token": "x" * 30}, expect=410, label="fg-link-falsch")
me = call(ben, "/api/me", expect=200, label="ben-me-sicht")
check(me.get("selbst_eintragen") is True and [p["id"] for p in me["sichtbar"]] == [K], "ben sieht genau Anna")
t = call(ben, f"/api/today?von={K}", expect=200, label="ben-today-anna")
check(t.get("fremd") and t.get("zyklus_person") == "Anna" and t.get("phase") == "menstrual", "ben liest Annas Status")
check(t.get("log") is None, "Annas Notiz bleibt privat (today)")
cal = call(ben, f"/api/calendar?month={today.strftime('%Y-%m')}&von={K}", expect=200, label="ben-calendar-anna")
check(not any(g.get("has_log") or g.get("log") for g in cal["tage"]), "Annas Notizen bleiben privat (Kalender)")
check(any(g.get("has_log") for g in call(anna, "/api/calendar?month=" + today.strftime("%Y-%m"),
      expect=200, label="anna-calendar")["tage"]), "Anna sieht eigene Notiz")
call(ben, f"/api/stats?von={K}", expect=200, label="ben-stats-anna")
nk = len(call(anna, "/api/periods", expect=200, label="anna-perioden")["perioden"])
# Schreiben geht immer nur in den EIGENEN Zyklus, auch mit ?von=
call(ben, f"/api/period?von={K}", body={"start": d(-10), "ende": d(-6)}, expect=200, label="ben-eigene-periode")
call(ben, f"/api/log?von={K}", body={"datum": d(0), "kommentar": "Ben"}, expect=200, label="ben-eigene-notiz")
check(len(call(anna, "/api/periods", expect=200, label="anna-perioden-2")["perioden"]) == nk, "Annas Perioden unverändert")
check(len(call(ben, "/api/periods", expect=200, label="ben-perioden")["perioden"]) == 1, "Ben hat eigenen Zyklus")
call(ben, f"/api/period?start={d(-3)}&von={K}", method="DELETE", body={}, expect=200, label="ben-loescht-nur-eigenes")
check(len(call(anna, "/api/periods", expect=200, label="anna-perioden-3")["perioden"]) == nk, "Annas Perioden weiter unverändert")
# gegenseitig + mehrere
la = call(ben, "/api/freigabe/link", body={}, expect=200, label="fg-ben-link")
call(anna, "/api/freigabe/annehmen", body={"token": la["token"]}, expect=200, label="fg-gegenseitig")
check(call(anna, f"/api/today?von={A}", expect=200, label="anna-liest-ben").get("zyklus_person") == "Ben", "Anna liest Ben")
call(dritte, "/api/freigabe/annehmen", body={"token": l2["token"]}, expect=200, label="fg-dritte")
fk = call(anna, "/api/freigaben", expect=200, label="anna-freigaben")
check(sorted(p["id"] for p in fk["meine"]) == sorted([A, D]) and [p["id"] for p in fk["sichtbar"]] == [A],
      "Anna: 2 sehen mit, sie sieht Ben")
call(dritte, f"/api/today?von={A}", expect=403, label="fg-ohne-freigabe")
call(dritte, "/api/today?von=abc", expect=400, label="fg-von-unsinn")
# zurücknehmen (Zyklus-Person) wirkt sofort, die andere Richtung bleibt
call(anna, f"/api/freigabe?wer={A}", method="DELETE", body={}, expect=200, label="fg-zuruecknehmen")
call(ben, f"/api/today?von={K}", expect=403, label="fg-nach-zuruecknehmen")
call(anna, f"/api/today?von={A}", expect=200, label="fg-gegenrichtung-bleibt")
call(anna, f"/api/freigabe?wer={A}", method="DELETE", body={}, expect=404, label="fg-doppelt-zurueck")
# beenden (Mitlesende*r)
call(dritte, f"/api/freigabe?von={K}", method="DELETE", body={}, expect=200, label="fg-beenden")
call(dritte, f"/api/today?von={K}", expect=403, label="fg-nach-beenden")
call(dritte, "/api/freigabe", method="DELETE", body={}, expect=400, label="fg-loeschen-ohne-ziel")
# offenen Link zurückziehen
l3 = call(anna, "/api/freigabe/link", body={"fuer": "Mama"}, expect=200, label="fg-link3")
offen = call(anna, "/api/freigaben", expect=200, label="anna-offen")["offen"]
check(len(offen) == 1 and offen[0]["fuer"] == "Mama", "offener Link gelistet (ohne Schlüssel)")
check("hash" not in offen[0] and "token" not in offen[0], "offene Links ohne Schlüssel")
call(dritte, f"/api/freigabe/link?id={offen[0]['id']}", method="DELETE", body={}, expect=404, label="fg-fremden-link-loeschen")
call(anna, f"/api/freigabe/link?id={offen[0]['id']}", method="DELETE", body={}, expect=200, label="fg-link-zurueckziehen")
check(not call(dritte, "/api/freigabe/status?token=" + l3["token"], expect=200, label="fg-status-zurueck").get("gültig"),
      "zurückgezogener Link ungültig")
call(dritte, "/api/freigabe/annehmen", body={"token": l3["token"]}, expect=410, label="fg-zurueckgezogen-annehmen")
# höchstens 10 offene Links
for i in range(10): call(dritte, "/api/freigabe/link", body={}, expect=200, label=f"fg-viele-{i}")
call(dritte, "/api/freigabe/link", body={}, expect=409, label="fg-zu-viele")
# nur mitlesen
call(dritte, "/api/settings", body={"selbst_eintragen": False}, expect=200, label="fg-nur-lesen")
check(call(dritte, "/api/me", expect=200, label="dritte-me-2").get("selbst_eintragen") is False, "selbst_eintragen aus")
call(dritte, "/api/settings", body={"avg_cycle": 30}, expect=200, label="fg-settings-ohne-feld")
check(call(dritte, "/api/me", expect=200, label="dritte-me-3").get("selbst_eintragen") is False, "selbst_eintragen bleibt aus")
call(anna, "/api/stats", expect=200, label="anna-stats")

# 9. Zyklus beenden (Ende auf heute setzen)
call(anna, "/api/period", body={"start": d(-3), "ende": d(0), "starke": "mittel", "kommentar": "aktuell"},
     expect=200, label="anna-periode-update")
call(anna, "/api/periods", expect=200, label="anna-periodenliste")

# 9b. Passwort ändern
PW2 = "Neu" + "Zyklus" + "2026" + "?"
call(mk(), "/api/password", body={"alt": "x", "neu": PW2, "neu2": PW2}, expect=401, label="pw-anon")
call(anna, "/api/password", body={"alt": "falsich1234", "neu": PW2, "neu2": PW2}, expect=401, label="pw-alt-falsch")
call(anna, "/api/password", body={"alt": PW1, "neu": "kurz", "neu2": "kurz"}, expect=400, label="pw-zu-kurz")
call(anna, "/api/password", body={"alt": PW1, "neu": PW2, "neu2": PW2 + "x"}, expect=400, label="pw-ungleich")
call(anna, "/api/password", body={"alt": PW1, "neu": PW2, "neu2": PW2}, expect=200, label="pw-geaendert")
call(anna, "/api/me", expect=200, label="pw-sitzung-lebt")
call(mk(), "/api/login", body={"username": "anna", "password": PW1}, expect=401, label="pw-login-alt-abgelehnt")
call(anna, "/api/login", body={"username": "anna", "password": PW2}, expect=200, label="pw-login-neu")

# 10. Nichteingeloggter -> 401; Nicht-Admin -> 403
call(mk(), "/api/today", expect=401, label="anon-today")
call(anna, "/api/admin/invite", body={}, expect=403, label="anna-invite-verboten")

# 10b. Admin löscht Konto → Freigaben + offene Links weg
l4 = call(anna, "/api/freigabe/link", body={}, expect=200, label="fg-link4")
call(dritte, "/api/freigabe/annehmen", body={"token": l4["token"]}, expect=200, label="fg-dritte-wieder")
call(admin, "/api/admin/user?username=hacker", method="DELETE", body={}, expect=200, label="admin-loescht-dritte")
check([p["id"] for p in call(anna, "/api/freigaben", expect=200, label="anna-freigaben-2")["meine"]] == [],
      "Freigabe des gelöschten Kontos weg")

# 10c. Ziel, Fruchtbarkeitszeichen, Schwangerschaft, Push, Export, Konto selbst löschen
def roh(op, path):
    req = urllib.request.Request(BASE + path, headers={"X-Requested-With": "zyklus-app"})
    try:
        with op.open(req, timeout=10) as r: return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e: return e.code, "", b""
call(anna, "/api/settings", body={"ziel": "kinderwunsch"}, expect=200, label="ziel")
call(anna, "/api/settings", body={"ziel": "quatsch"}, expect=200, label="ziel-unsinn")
check(call(anna, "/api/me", expect=200, label="ziel-me")["settings"]["ziel"] == "kinderwunsch", "Ziel gespeichert, Unsinn ignoriert")
call(anna, "/api/log", body={"date": d(0), "temp": "36,55", "lh": "positiv", "schleim": "spinnbar"}, expect=200, label="zeichen")
call(anna, "/api/log", body={"date": d(0), "temp": "45"}, expect=400, label="zeichen-temp-unsinn")
cal = call(anna, "/api/calendar?monat=" + today.strftime("%Y-%m"), expect=200, label="zeichen-kalender")
heute_log = next(g for g in cal["tage"] if g["date"] == d(0)).get("log") or {}
check(heute_log.get("temp") == 36.55 and heute_log.get("lh") == "positiv", "Zeichen gespeichert (Komma → Punkt)")
check(call(anna, "/api/today", expect=200, label="zeichen-today")["fruchtbarkeit"] == 2, "spinnbarer Schleim heute → sehr fruchtbar")
cal_a = call(ben, f"/api/calendar?monat={today.strftime('%Y-%m')}&von={K}", expect=[200, 403], label="zeichen-mitleser")
check(not any(g.get("log") for g in (cal_a or {}).get("tage", [])), "Mitlesende sehen keine Zeichen")
check("kurve" not in call(ben, f"/api/stats?von={K}", expect=[200, 403], label="kurve-mitleser"), "Mitlesende bekommen keine Kurve")
check("kurve" in call(anna, "/api/stats", expect=200, label="kurve-eigen"), "eigene Temperaturkurve da")
call(anna, "/api/schwanger", body={"an": True}, expect=200, label="schwanger-an")
t = call(anna, "/api/today", expect=200, label="schwanger-today")
check(t.get("schwanger", {}).get("ssw", "").startswith("0+"), f"Schwanger ab letzter Periode: SSW {t.get('schwanger', {}).get('ssw')}")
call(anna, "/api/schwanger", body={"an": True, "seit": d(5)}, expect=400, label="schwanger-zukunft")
call(anna, "/api/schwanger", body={"an": False}, expect=200, label="schwanger-aus")
check("schwanger" not in call(anna, "/api/today", expect=200, label="schwanger-weg"), "Schwangerschaftsmodus beendet")
p = call(anna, "/api/push", expect=200, label="push-stand")
check("einst" in p and p["abos"] == [], "Push-Stand ohne Abos")
gut = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}
call(anna, "/api/push/abo", body={**gut, "endpoint": "https://10.0.0.1/x"}, expect=400, label="push-fremder-dienst")
call(anna, "/api/push/abo", body={**gut, "endpoint": "http://fcm.googleapis.com/x"}, expect=400, label="push-ohne-https")
call(anna, "/api/push/abo", body=gut, expect=200, label="push-abo")
call(anna, "/api/push/einst", body={"uhr_messen": "25:00"}, expect=400, label="push-uhr-unsinn")
call(anna, "/api/push/einst", body={"uhr_messen": "06:15", "uhr_periode": "19:30", "periode": True, "messen": True}, expect=200, label="push-einst")
p = call(anna, "/api/push", expect=200, label="push-stand-2")
check(p["einst"]["uhr_messen"] == "06:15" and p["einst"]["uhr_periode"] == "19:30" and p["einst"]["uhr_test"] == "08:00"
      and p["einst"]["messen"] == 1 and p["einst"]["fruchtbar"] == 0, "Push-Einstellungen + eigene Uhrzeiten gespeichert")
call(anna, "/api/push/einst", body={"periode": True, "messen": True, "anfragen": False}, expect=200, label="push-einst-anfragen-aus")
e3 = call(anna, "/api/push", expect=200, label="push-stand-3")["einst"]
check(e3["anfragen"] == 0 and e3["uhr_messen"] == "06:15", "Schalter gespeichert, Uhrzeiten bleiben ohne Angabe erhalten")
call(anna, "/api/push/test", body={}, expect=200, label="push-test")
call(anna, "/api/push/abo", method="DELETE", body={"endpoint": gut["endpoint"]}, expect=200, label="push-abo-weg")
code, typ, inhalt = roh(anna, "/api/export/csv")
check(code == 200 and "csv" in typ and "Periode" in inhalt.decode("utf-8-sig"), "CSV-Export")
code, typ, inhalt = roh(anna, "/api/export/json")
check(code == 200 and json.loads(inhalt)["perioden"], "JSON-Export")
code, typ, inhalt = roh(anna, "/api/export/bericht")
check(code == 200 and "Zyklusbericht" in inhalt.decode(), "Arztbericht")
check(roh(mk(), "/api/export/csv")[0] == 401, "Export ohne Anmeldung verboten")
call(ben, "/api/me", method="DELETE", body={"passwort": "falsch12345"}, expect=401, label="selbst-loeschen-pw-falsch")
call(admin, "/api/me", method="DELETE", body={"passwort": ADMIN_PW}, expect=403, label="admin-loescht-sich-nicht")
call(ben, "/api/me", method="DELETE", body={"passwort": PW1}, expect=200, label="selbst-loeschen")
call(ben, "/api/me", expect=401, label="selbst-geloescht-abgemeldet")
check(call(anna, "/api/freigaben", expect=200, label="anna-freigaben-3")["meine"] == [], "Freigabe an gelöschtes Konto weg")

# 10d. Zugang anfragen ohne Einladung → Admin nimmt an / lehnt ab
neu_pw = "Anfrage" + "Probe" + "1"
anf = {"username": "Neue.Person", "display_name": "Neue Person", "password": neu_pw, "password2": neu_pw, "nachricht": "<b>Hallo</b>"}
call(mk(), "/api/anfrage", body=anf, expect=200, label="anfrage")
call(mk(), "/api/anfrage", body=anf, expect=409, label="anfrage-doppelt")
call(mk(), "/api/anfrage", body={**anf, "username": "anna"}, expect=409, label="anfrage-name-vergeben")
call(mk(), "/api/anfrage", body={**anf, "username": "x"}, expect=400, label="anfrage-name-kurz")
call(mk(), "/api/login", body={"username": "neue.person", "password": neu_pw}, expect=403, label="anfrage-login-wartet")
call(mk(), "/api/login", body={"username": "neue.person", "password": "falsch12345"}, expect=401, label="anfrage-login-falsches-pw")
call(mk(), "/api/register", body={"code": "ABCDEF12", "username": "neue.person", "display_name": "Xaver",
     "password": neu_pw, "password2": neu_pw}, expect=[404, 409], label="anfrage-name-auch-fuer-einladung-belegt")
check(call(admin, "/api/me", expect=200, label="admin-zaehler")["anfragen_offen"] == 1, "Admin sieht Zähler 1")
check(call(anna, "/api/me", expect=200, label="anna-zaehler")["anfragen_offen"] == 0, "Nicht-Admin: Zähler 0")
call(anna, "/api/admin/anfragen", expect=403, label="anfragen-nicht-admin")
liste = call(admin, "/api/admin/anfragen", expect=200, label="anfragen-liste")["anfragen"]
check(len(liste) == 1 and liste[0]["nachricht"] == "<b>Hallo</b>" and "hash" not in liste[0], "Anfrage-Liste ohne Passwort-Hash")
call(admin, "/api/admin/anfrage", body={"id": liste[0]["id"], "annehmen": True}, expect=200, label="anfrage-annehmen")
neu_op = mk()
call(neu_op, "/api/login", body={"username": "neue.person", "password": neu_pw}, expect=200, label="anfrage-login-nach-annahme")
check(call(neu_op, "/api/me", expect=200, label="anfrage-me")["onboarded"] is False, "neues Konto startet mit Onboarding")
anf2 = {**anf, "username": "abgelehnt"}
call(mk(), "/api/anfrage", body=anf2, expect=200, label="anfrage-2")
id2 = call(admin, "/api/admin/anfragen", expect=200, label="anfragen-liste-2")["anfragen"][0]["id"]
call(admin, "/api/admin/anfrage", body={"id": id2, "annehmen": False}, expect=200, label="anfrage-ablehnen")
call(mk(), "/api/login", body={"username": "abgelehnt", "password": neu_pw}, expect=401, label="abgelehnt-kein-login")
check(call(admin, "/api/me", expect=200, label="admin-zaehler-0")["anfragen_offen"] == 0, "Zähler wieder 0")
call(mk(), "/api/anfrage", body={**anf, "username": "dritte.anfrage"}, expect=200, label="anfrage-3")
call(mk(), "/api/anfrage", body={**anf, "username": "vierte.anfrage"}, expect=429, label="anfrage-bremse-3-je-stunde")

# 10b. Schreiben nur mit App-Header (sonst Login-CSRF per Formular) und nichts außerhalb von static/
req = urllib.request.Request(BASE + "/api/login", method="POST", headers={"Content-Type": "text/plain"},
                             data=json.dumps({"username": "anna", "password": PW2}).encode())
try: code = urllib.request.urlopen(req, timeout=10).status
except urllib.error.HTTPError as e: code = e.code
check(code == 403, "Login ohne App-Header abgelehnt")
import http.client
for pfad in ("/../server.py", "/..%2fserver.py", "/../static/../server.py"):
    hc = http.client.HTTPConnection(BASE.split("//")[1], timeout=10); hc.request("GET", pfad)
    check(hc.getresponse().status == 404, f"kein Zugriff außerhalb von static/ ({pfad})"); hc.close()

# 11. Logout
call(anna, "/api/logout", body={}, expect=200, label="anna-logout")
call(anna, "/api/today", expect=401, label="anna-nach-logout")

print("\n" + ("ALLES OK — 0 Fehler" if not FAILS else f"{len(FAILS)} FEHLER:\n" + "\n".join(FAILS)))
sys.exit(1 if FAILS else 0)

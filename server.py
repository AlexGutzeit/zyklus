#!/usr/bin/env python3
# Zyklus-PWA: Perioden-Tracker mit Benutzerkonten, Freigaben zum Mitlesen, SQLite.
# Nur Python-Stdlib — läuft ohne Installation:  python3 server.py [--port 8765]
# Daten bleiben lokal in dieser Datei (perioden.db), keine externen Dienste.
import argparse, base64, hashlib, hmac, json, os, re, secrets, sqlite3, sys, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ZYKLUS_DB", os.path.join(BASE, "perioden.db"))
STATIC = os.path.join(BASE, "static")
SESSION_TTL = 30 * 24 * 3600          # 30 Tage angemeldet
INVITE_TTL = 30 * 24 * 3600           # Einladungslinks verfallen nach 30 Tagen
FREIGABE_TTL = 7 * 24 * 3600          # Freigabe-Links (Zyklus teilen) gelten 7 Tage, einmal
MAX_OFFENE_LINKS = 10
PBKDF2_ITERS = 240_000
login_attempts = {}                    # ip -> [(ts, ...)] einfache Brems-Liste
anfrage_zeiten = {}                    # ip -> [ts] gestellte Zugangsanfragen (max. 3 je Stunde)
ANFRAGE_TTL = 30 * 24 * 3600           # unbeantwortete Zugangsanfragen verfallen nach 30 Tagen
MAX_OFFENE_ANFRAGEN = 20
# Reverse-Proxy (Caddy), dem X-Forwarded-For/-Proto geglaubt wird; leer = keiner
TRUSTED_PROXY = os.environ.get("ZYKLUS_PROXY", "")
MAX_BODY = 64 * 1024
# Web-Push: Schlüssel und Auslöser legt der Sendedienst (erinnerung.py) neben die Datenbank
PUSH_DIR = os.path.dirname(os.path.abspath(DB_PATH))
# Erinnerungen: Voreinstellung je Konto; jede Art hat ihre eigene Uhrzeit (Zugangsanfragen kommen sofort)
PUSH_VORGABE = {"periode": 1, "fruchtbar": 1, "test": 1, "messen": 0, "mitlesen": 0, "diskret": 0, "anfragen": 1,
                "uhr_periode": "08:00", "uhr_fruchtbar": "08:00", "uhr_test": "08:00", "uhr_messen": "06:30"}
PUSH_UHR = {"periode": "uhr_periode", "ssw": "uhr_periode", "fruchtbar": "uhr_fruchtbar",
            "test": "uhr_test", "test-frueh": "uhr_test", "messen": "uhr_messen"}
PUSH_DIENSTE = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
                "web.push.apple.com", ".push.apple.com", ".notify.windows.com")
GESPERRT = "!"                         # Hash-Platzhalter: Konto ohne gültiges Passwort

# ---------------------------------------------------------------- DB
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    con = db(); c = con.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
      salt TEXT NOT NULL, hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user',
      created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS invites(
      code TEXT PRIMARY KEY, created_by INTEGER NOT NULL, created REAL NOT NULL,
      used_by INTEGER, used_at REAL);
    CREATE TABLE IF NOT EXISTS sessions(
      token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS freigaben(
      owner_id INTEGER NOT NULL, viewer_id INTEGER NOT NULL, created REAL NOT NULL,
      PRIMARY KEY(owner_id, viewer_id));
    CREATE TABLE IF NOT EXISTS freigabe_links(
      id INTEGER PRIMARY KEY, hash TEXT UNIQUE NOT NULL, owner_id INTEGER NOT NULL,
      fuer TEXT, created REAL NOT NULL, expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS settings(
      user_id INTEGER PRIMARY KEY, avg_cycle INTEGER DEFAULT 28,
      period_len INTEGER DEFAULT 5, luteal INTEGER DEFAULT 14, onboarded INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS cycles(
      id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
      start TEXT NOT NULL, end TEXT, UNIQUE(user_id, start));
    CREATE TABLE IF NOT EXISTS setup_links(
      hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS day_logs(
      user_id INTEGER NOT NULL, date TEXT NOT NULL,
      symptoms TEXT DEFAULT '[]', mood TEXT, energy INTEGER, note TEXT,
      PRIMARY KEY(user_id, date));
    """)
    spalten = [r[1] for r in c.execute("PRAGMA table_info(settings)")]
    if "selbst_eintragen" not in spalten:   # 0 = hat keinen eigenen Zyklus, liest nur mit
        c.execute("ALTER TABLE settings ADD COLUMN selbst_eintragen INTEGER DEFAULT 1")
    if "ziel" not in spalten:               # beobachten | kinderwunsch | verhuetung
        c.execute("ALTER TABLE settings ADD COLUMN ziel TEXT DEFAULT 'beobachten'")
    if "schwanger_seit" not in spalten:     # 1. Tag der letzten Periode vor der Schwangerschaft
        c.execute("ALTER TABLE settings ADD COLUMN schwanger_seit TEXT")
    spalten = [r[1] for r in c.execute("PRAGMA table_info(day_logs)")]
    for sp, typ in (("temp", "REAL"), ("lh", "TEXT"), ("schleim", "TEXT")):   # Fruchtbarkeitszeichen
        if sp not in spalten: c.execute(f"ALTER TABLE day_logs ADD COLUMN {sp} {typ}")
    # Web-Push: Abos je Gerät, Einstellungen je Konto, Protokoll gegen Doppelsendungen
    c.executescript("""
    CREATE TABLE IF NOT EXISTS push_abos(
      id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, endpoint TEXT UNIQUE NOT NULL,
      p256dh TEXT NOT NULL, auth TEXT NOT NULL, created REAL NOT NULL, test INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS push_einst(
      user_id INTEGER PRIMARY KEY, uhrzeit TEXT DEFAULT '08:00', periode INTEGER DEFAULT 1,
      fruchtbar INTEGER DEFAULT 1, test INTEGER DEFAULT 1, messen INTEGER DEFAULT 0,
      mitlesen INTEGER DEFAULT 0, diskret INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS anfragen(
      id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
      salt TEXT NOT NULL, hash TEXT NOT NULL, nachricht TEXT, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS push_gesendet(
      user_id INTEGER NOT NULL, fuer_id INTEGER NOT NULL, art TEXT NOT NULL, bezug TEXT NOT NULL,
      zeit REAL NOT NULL, PRIMARY KEY(user_id, fuer_id, art, bezug));
    """)
    spalten = [r[1] for r in c.execute("PRAGMA table_info(push_einst)")]
    if "anfragen" not in spalten:   # Admins: neue Zugangsanfragen
        c.execute("ALTER TABLE push_einst ADD COLUMN anfragen INTEGER DEFAULT 1")
    for sp in ("uhr_periode", "uhr_fruchtbar", "uhr_test", "uhr_messen"):   # eigene Uhrzeit je Erinnerung
        if sp not in spalten:
            c.execute(f"ALTER TABLE push_einst ADD COLUMN {sp} TEXT")
            if sp != "uhr_messen": c.execute(f"UPDATE push_einst SET {sp}=uhrzeit")   # bisherige gemeinsame Zeit
    # Alte 1:1-Verknüpfung (families/partners) in Freigaben übernehmen, dann entfernen
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='partners'").fetchone():
        c.execute("INSERT OR IGNORE INTO freigaben(owner_id,viewer_id,created) "
                  "SELECT f.owner_id, p.partner_id, p.joined FROM partners p JOIN families f ON f.id=p.family_id")
        c.execute("DROP TABLE partners")
    c.execute("DROP TABLE IF EXISTS families")
    con.commit(); con.close()

def bootstrap_admin():
    """Erster Start: Admin-Konto anlegen (ZYKLUS_ADMIN_USER / ZYKLUS_ADMIN_PASS).
    Ohne ZYKLUS_ADMIN_PASS bleibt das Konto gesperrt, bis jemand über den Einmal-Link aus dem
    Startprotokoll oder mit `server.py --passwort admin` ein Passwort setzt — so landet kein Passwort im Protokoll."""
    con = db()
    if con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        con.close(); return None
    user = os.environ.get("ZYKLUS_ADMIN_USER", "admin")
    pw = os.environ.get("ZYKLUS_ADMIN_PASS")
    salt, h = hash_pw(pw) if pw else ("", GESPERRT)
    con.execute("INSERT INTO users(username,display_name,salt,hash,role,created) VALUES(?,?,?,?,?,?)",
                (user, "Admin", salt, h, "admin", time.time()))
    con.execute("INSERT INTO settings(user_id) VALUES(?)", (con.execute(
        "SELECT id FROM users WHERE username=?", (user,)).fetchone()[0],))
    con.commit(); con.close()
    return user, bool(pw)

def oeffentliche_adresse(port=None):
    """Adresse, unter der die App von außen erreichbar ist (für Links); ohne ZYKLUS_PUBLIC_URL dieser Rechner."""
    url = os.environ.get("ZYKLUS_PUBLIC_URL") or f"http://localhost:{port or os.environ.get('ZYKLUS_PORT') or 8765}/"
    return url if url.endswith("/") else url + "/"

def admin_ohne_passwort():
    """Erster Admin, solange noch KEIN Admin ein Passwort hat — sonst None."""
    con = db()
    if con.execute("SELECT 1 FROM users WHERE role='admin' AND hash<>?", (GESPERRT,)).fetchone():
        con.close(); return None
    r = con.execute("SELECT username FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
    con.close()
    return r[0] if r else None

def einmal_link(user, minuten, port=None):
    """Kommandozeile: einmaligen Link zum Passwort-Setzen erzeugen (für unterwegs, ohne Passwort im Chat).
    Gespeichert wird nur der SHA-256 des Schlüssels; Öffnen allein verbraucht nichts, erst das Absenden."""
    con = db()
    row = con.execute("SELECT id FROM users WHERE username=?", (user,)).fetchone()
    if not row: sys.exit(f"Kein Konto '{user}'")
    con.execute("DELETE FROM setup_links WHERE user_id=? OR expires<?", (row[0], time.time()))
    tok = secrets.token_urlsafe(24)
    con.execute("INSERT INTO setup_links(hash,user_id,expires) VALUES(?,?,?)",
                (hashlib.sha256(tok.encode()).hexdigest(), row[0], time.time() + minuten * 60))
    con.commit(); con.close()
    print(f"Einmal-Link für {user} (gültig {minuten} min, einmal):\n{oeffentliche_adresse(port)}?passwort={tok}",
          flush=True)

def setup_link_pruefen(con, tok):
    """Gültiger Einmal-Link → (user_id, username), sonst None."""
    if not tok or len(tok) > 64: return None
    return con.execute("SELECT u.id, u.username FROM setup_links l JOIN users u ON u.id=l.user_id "
                       "WHERE l.hash=? AND l.expires>?",
                       (hashlib.sha256(tok.encode()).hexdigest(), time.time())).fetchone()

def passwort_setzen(user):
    """Kommandozeile: Passwort für ein Konto setzen (Eingabe verdeckt), alle Sitzungen abmelden."""
    import getpass
    con = db()
    row = con.execute("SELECT id FROM users WHERE username=?", (user,)).fetchone()
    if not row: sys.exit(f"Kein Konto '{user}'")
    pw = getpass.getpass(f"Neues Passwort für {user}: ")
    if len(pw) < 8: sys.exit("Zu kurz (mind. 8 Zeichen)")
    if getpass.getpass("Wiederholen: ") != pw: sys.exit("Stimmt nicht überein")
    salt, h = hash_pw(pw)
    con.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (salt, h, row[0]))
    con.execute("DELETE FROM sessions WHERE user_id=?", (row[0],))
    con.commit(); con.close()
    print(f"Passwort für {user} gesetzt.")

# ---------------------------------------------------------------- Passwörter
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF2_ITERS).hex()
    return salt, h

def check_pw(pw, salt, h):
    if h == GESPERRT or not salt: return False
    return hmac.compare_digest(hash_pw(pw, salt)[1], h)

# ---------------------------------------------------------------- Zyklus-Engine
PHASE_TEXT = {
 "menstrual": {
   "title": "Menstruationsphase",
   "emoji": "🩸",
   "hormone": "Östrogen und Progesteron sind auf ihrem Tiefpunkt.",
   "energie": "Niedrig bis schwankend — der Körper leistet Schwerstarbeit.",
   "sport": "Sanft ist Trumpf: Spaziergang, Yoga, Stretching. Der Körper braucht extra Erholung.",
   "power": "Ruhe und Selbstfürsorge. Große Projekte lieber anpacken, wenn die Energie zurückkommt.",
   "liebe": "Wärme, Nähe, Geborgenheit — Pausen sind erlaubt und wichtig.",
 },
 "follikular": {
   "title": "Follikelphase",
   "emoji": "🌱",
   "hormone": "Das Östrogen steigt stetig an — wie ein natürlicher Energieschub.",
   "energie": "Steigend! Ideal für Krafttraining, Intervalle und neue Projekte.",
   "sport": "Jetzt sind intensive Einheiten drin: Kraft, Intervalle, Laufen. Gute Zeit, um neue Bewegungsabläufe zu lernen.",
   "power": "Hochphase für Konzentration und Motivation — Welt erobern, aber Pausen nicht vergessen.",
   "liebe": "Euphorisch und unternehmungslustig, die beste Zeit für Dates und Unternehmungen.",
 },
 "ovulation": {
   "title": "Eisprung-Phase",
   "emoji": "✨",
   "hormone": "Östrogen-Peak, dann LH-Schub — das Ei wird freigesetzt (überlebt 12–24 h).",
   "energie": "Höhepunkt des Zyklus: viele Frauen fühlen sich jetzt am besten, selbstbewusst und energiegeladen.",
   "sport": "Beste Zeit für Höchstleistungen: Wettkampf, Personal Best, intensives Krafttraining.",
   "power": "Selbstbewusstsein und Ausstrahlung auf Maximum — Verhandlungen, Präsentationen, Dates.",
   "liebe": "Höchste Anziehungskraft. Und: höchste Fruchtbarkeit — Verhütung nicht dem Kalender überlassen!",
 },
 "lueal": {
   "title": "Lutealphase",
   "emoji": "🌾",
   "hormone": "Progesteron dominiert, Östrogen sinkt. Körpertemperatur und Puls steigen leicht.",
   "energie": "Anfangs noch gut, dann zunehmend sinkend. Heißhunger ist normal — der Körper braucht Energie.",
   "sport": "Moderat: Schwimmen, Rad, Pilates. Technik-lastiges reduzieren (erhöhtes Verletzungsrisiko), Hitze meidet man besser.",
   "power": "Lieblingsroutinen pflegen statt neue Rekorde. Ausreichend Schlaf ist jetzt Pflichtprogramm.",
   "liebe": "Rückzug und Verständnis statt Leistungsdruck. Sanfte Bewegung hilft gegen Stimmungstiefs.",
 },
 "pms": {
   "title": "Prämenstruelles Syndrom (PMS)",
   "emoji": "🌩️",
   "hormone": "Hormone fallen ab — Progesteron-Entzug kann Stimmung, Brust, Verdauung durcheinanderbringen.",
   "energie": "Tiefpunkt kurz vor der Blutung. Erschöpfung, Reizbarkeit, Heißhunger — alles normal.",
   "sport": "Leicht: Yoga, Spaziergang, Stretching. Kein Grund für Hochleistungssport, Bewegung lindert aber Krämpfe und Stimmung.",
   "power": "Selbstfürsorge-Modus: frühe Abende, magnesiumreiche Kost, warmes Bad. Und Verständnis von außen 🤍",
   "liebe": "Kuschelmodus. Jetzt zählt Geduld und Zuvorkommenheit mehr als große Worte.",
 },
}

def _iso(d): return d.isoformat()

def day_from_iso(s):
    import datetime
    return datetime.date.fromisoformat(s)

# Chance einer Empfängnis bei Verkehr nur an Tag x relativ zum Eisprung (Wilcox et al., NEJM 1995).
# Danach nichts mehr: das Ei lebt 12–24 h, Spermien bis zu 5 Tage.
EMPFAENGNIS = {-5: .10, -4: .16, -3: .14, -2: .27, -1: .31, 0: .33}
SIGMA_VORGABE = 2.0    # angenommene Streuung der Zykluslänge (Tage), solange kaum echte Zyklen da sind
SIGMA_LUTEAL = 1.0     # auch die Gelbkörperphase schwankt von Zyklus zu Zyklus etwas
GRENZE_MOEGLICH = .03  # ab dieser Tageschance „fruchtbar möglich“
GRENZE_HOCH = .13      # „sehr fruchtbar“: mindestens das UND 75 % des Spitzenwerts

SCHLEIM = ["trocken", "feucht", "cremig", "spinnbar", "wässrig"]   # wie bei NFP/Sensiplan, aufsteigend
SCHLEIM_FRUCHTBAR = {"spinnbar", "wässrig"}
ZIELE = ("beobachten", "kinderwunsch", "verhuetung")

def eisprung_aus_zeichen(zeichen, von, bis):
    """Eisprung aus eingetragenen Zeichen zwischen von und bis (date) → (datum, sigma, quelle) oder None.
    LH-Test: Eisprung etwa 1 Tag nach dem ersten positiven Test (ab Zyklustag 6).
    Temperatur (Sensiplan vereinfacht): 3 Messungen höher als alle 6 davor, die dritte mind. 0,2 °C
    darüber → Eisprung am Tag vor der ersten höheren Messung."""
    import datetime
    tag = datetime.timedelta(days=1)
    tage = sorted(day_from_iso(d) for d in zeichen if von.isoformat() <= d <= bis.isoformat())
    lh = [d for d in tage if zeichen[d.isoformat()].get("lh") == "positiv" and (d - von).days >= 5]
    temps = [(d, zeichen[d.isoformat()]["temp"]) for d in tage if zeichen[d.isoformat()].get("temp")]
    t_ov = None
    for i in range(6, len(temps) - 2):
        grenze = max(t for _, t in temps[i - 6:i])
        drei = [t for _, t in temps[i:i + 3]]
        if all(t > grenze for t in drei) and drei[2] >= grenze + 0.2 - 1e-9:
            t_ov = temps[i][0] - tag; break
    l_ov = lh[0] + tag if lh else None
    if l_ov and t_ov:
        return (l_ov, 0.5, "LH-Test + Temperatur") if abs((l_ov - t_ov).days) <= 2 else (t_ov, 1.0, "Temperatur")
    if l_ov: return l_ov, 0.8, "LH-Test"
    if t_ov: return t_ov, 1.0, "Temperatur"
    return None

def zyklus_modell(settings, cycles, zeichen=None):
    """Was die Einträge über den Zyklus verraten: Länge, deren Streuung, Blutungsdauer, Gelbkörperphase."""
    import statistics
    zeichen = zeichen or {}
    starts = [c["start"] for c in cycles]
    laengen = [l for l in ((day_from_iso(b) - day_from_iso(a)).days for a, b in zip(starts, starts[1:]))
               if 18 <= l <= 60]
    gute = laengen
    if len(laengen) >= 4:   # Ausreißer (meist eine vergessene Periode → doppelte Länge) nicht mitrechnen
        med = statistics.median(laengen)
        gute = [l for l in laengen if abs(l - med) <= max(7, med * .25)]
    fenster = gute[-6:]
    n = len(fenster)
    avg = round(sum(fenster) / n) if n else settings["avg_cycle"]
    sd = statistics.pstdev(fenster) if n >= 2 else 0.0
    # Wenige Zyklen sagen wenig über die Streuung: mit der Vorgabe mischen (wirkt wie 2 Zyklen)
    sigma_l = ((n * sd ** 2 + 2 * SIGMA_VORGABE ** 2) / (n + 2)) ** 0.5
    dauer = [(day_from_iso(c["end"]) - day_from_iso(c["start"])).days + 1 for c in cycles if c.get("end")]
    dauer = [x for x in dauer if 1 <= x <= 15][-6:]
    # Gelbkörperphase aus Zyklen mit bestätigtem Eisprung: nächster Beginn − Eisprung
    lut = []
    if zeichen:
        import datetime
        for a, b in zip(starts, starts[1:]):
            e = eisprung_aus_zeichen(zeichen, day_from_iso(a), day_from_iso(b) - datetime.timedelta(days=1))
            if e:
                l = (day_from_iso(b) - e[0]).days
                if 7 <= l <= 20: lut.append(l)
    lut = lut[-6:]
    return {"avg": avg, "sigma_l": sigma_l, "sd": sd, "n": n, "laengen": laengen,
            "ausreisser": len(laengen) - len(gute),
            "period_len": round(sum(dauer) / len(dauer)) if dauer else settings["period_len"],
            "period_len_gelernt": bool(dauer),
            "luteal": max(10, min(16, round(sum(lut) / len(lut)))) if lut else settings["luteal"],
            "luteal_gemessen": len(lut)}

def eisprung_tag(laenge, luteal):
    # Eisprung = Gelbkörperphase VOR der nächsten Periode (28er Zyklus, 14er Lutealphase → Tag 14)
    return max(10, min(laenge - luteal, laenge - 9))

def fruchtbarkeit(ov_tag, sigma):
    """Stufe je Zyklustag (1 = möglich, 2 = sehr fruchtbar), wenn der Eisprung um ov_tag
    mit Streuung sigma (Normalverteilung) liegt. Tage ohne Eintrag: kaum fruchtbar."""
    import math
    K = math.ceil(3 * sigma)
    gew = {ov_tag + k: math.exp(-k * k / (2 * sigma * sigma)) for k in range(-K, K + 1) if ov_tag + k >= 6}
    z = sum(gew.values())
    chance = {}
    for o, w in gew.items():
        for x, c in EMPFAENGNIS.items():
            chance[o + x] = chance.get(o + x, 0) + w / z * c
    hoch = max(GRENZE_HOCH, .75 * max(chance.values()))
    return {t: (2 if v >= hoch else 1) for t, v in chance.items() if v >= GRENZE_MOEGLICH}

# Schwangerschaft: Meilensteine nach vollendeten Wochen (SSW-Zählung ab 1. Tag der letzten Periode,
# Vorsorge nach den Mutterschafts-Richtlinien)
MEILENSTEINE = [
    (0, "Gezählt wird ab dem 1. Tag der letzten Periode — die Befruchtung war etwa in der 3. Woche."),
    (4, "Die Einnistung ist geschafft, der Test schlägt an. Zeit für einen Termin bei der Frauenärztin; Folsäure weiter nehmen."),
    (6, "Im Ultraschall ist meist schon das Herz zu sehen. Bei der ersten Vorsorge wird der Mutterpass angelegt."),
    (7, "Jetzt schon an eine Hebamme denken — viele sind früh ausgebucht."),
    (8, "9.–12. SSW: erstes Ultraschall-Screening."),
    (13, "Das 1. Trimester ist geschafft — das Risiko einer Fehlgeburt ist jetzt deutlich kleiner."),
    (18, "19.–22. SSW: zweites Ultraschall-Screening."),
    (20, "Halbzeit! Viele spüren jetzt die ersten Bewegungen."),
    (23, "24.–28. SSW: Zuckertest (Schwangerschaftsdiabetes)."),
    (28, "Das 3. Trimester beginnt. 29.–32. SSW: drittes Ultraschall-Screening."),
    (34, "Der Mutterschutz beginnt 6 Wochen vor dem Termin — Kliniktasche packen?"),
    (37, "Ab 37+0 gilt ein Baby als termingerecht geboren."),
    (40, "Errechneter Termin — nur wenige Babys kommen genau heute."),
    (41, "Nach dem Termin: Kontrollen alle 2 Tage bei Ärztin oder Hebamme."),
]

def schwanger_status(settings, cycles, zeichen, today, m):
    """Schwangerschaft ab settings['schwanger_seit'] (1. Tag der letzten Periode)."""
    import datetime
    tag = datetime.timedelta(days=1)
    lmp = day_from_iso(settings["schwanger_seit"])
    e = eisprung_aus_zeichen(zeichen, lmp, lmp + 40 * tag) if zeichen else None
    if e:   et, grundlage = e[0] + 266 * tag, f"Eisprung ({e[2]})"          # Befruchtung + 38 Wochen
    else:   et, grundlage = lmp + (280 + m["avg"] - 28) * tag, f"letzte Periode, Zyklus {m['avg']} Tage"  # Naegele erweitert
    seit = (today - lmp).days
    if e: seit = (today - et).days + 280      # an den bestätigten Eisprung angepasst
    w, d = divmod(max(0, seit), 7)
    jetzt = [t for v, t in MEILENSTEINE if v <= w][-1]
    weiter = next(((v, t) for v, t in MEILENSTEINE if v > w), None)
    return {"lmp": _iso(lmp), "et": _iso(et), "et_grundlage": grundlage, "wochen": w, "tage": d,
            "ssw": f"{w}+{d}", "ssw_nr": w + 1, "bis_et": (et - today).days, "fortschritt": min(1, max(0, seit / 280)),
            "trimester": 1 if w < 13 else (2 if w < 28 else 3), "mutterschutz": _iso(et - 42 * tag),
            "meilenstein": jetzt, "naechstes": {"ab": weiter[0] + 1, "text": weiter[1]} if weiter else None}

def compute_status(settings, cycles, today, zeichen=None):
    """Zyklus-Status für 'today' (date). cycles: ALLE Einträge {start,end}, aufsteigend; zeichen: Datum →
    {temp, lh, schleim}. Liegt nach 'today' schon ein echter nächster Beginn vor, ist der Zyklus abgeschlossen
    und wird rückwärts von diesem Beginn gerechnet. Ein bestätigter Eisprung (LH/Temperatur) ersetzt die Schätzung."""
    import datetime
    tag = datetime.timedelta(days=1)
    zeichen = zeichen or {}
    m = zyklus_modell(settings, cycles, zeichen)
    luteal = m["luteal"]
    used_avg = m["avg"]
    heute = today.isoformat()
    ziel = settings.get("ziel") or "beobachten"
    if settings.get("schwanger_seit") and settings["schwanger_seit"] <= heute:
        return {"has_data": True, "schwanger": schwanger_status(settings, cycles, zeichen, today, m),
                "ziel": ziel, "avg_used": used_avg, "hinweise": [],
                "letzter_beginn": cycles[-1]["start"] if cycles else None}
    vorher = [c for c in cycles if c["start"] <= heute]
    if not vorher:
        return {"has_data": False, "avg_used": used_avg, "ziel": ziel}
    letzter = vorher[-1]
    last_d = day_from_iso(letzter["start"])
    naechster = next((c["start"] for c in cycles if c["start"] > heute), None)
    abgeschlossen = naechster is not None

    # Bestätigter Eisprung im zuletzt eingetragenen Zyklus (bis heute bzw. bis zum nächsten Beginn)
    bis = day_from_iso(naechster) - tag if abgeschlossen else today
    best = eisprung_aus_zeichen(zeichen, last_d, bis) if zeichen else None
    if abgeschlossen:
        laenge_doc = (day_from_iso(naechster) - last_d).days
    elif best:
        laenge_doc = (best[0] - last_d).days + 1 + luteal       # Periode ~Lutealphase nach dem Eisprung
    else:
        laenge_doc = used_avg
    ref, n_prev, laenge = last_d, 0, laenge_doc
    if not abgeschlossen:
        while (today - ref).days >= laenge:        # Periode nicht eingetragen → Folgezyklus angenommen
            ref = ref + laenge * tag; n_prev += 1; laenge = used_avg
    cd = (today - ref).days + 1                    # Zyklustag 1-basiert
    period_len = m["period_len"]
    if n_prev == 0 and letzter.get("end"):          # echte Dauer dieser Periode
        period_len = (day_from_iso(letzter["end"]) - last_d).days + 1
    quelle = None
    if n_prev == 0 and best:
        ov_day, sigma_o, quelle = (best[0] - ref).days + 1, best[1], best[2]
    else:
        ov_day = eisprung_tag(laenge, luteal)
        sigma_o = SIGMA_LUTEAL if abgeschlossen else (m["sigma_l"] ** 2 + SIGMA_LUTEAL ** 2) ** 0.5
    ov = ref + (ov_day - 1) * tag
    stufen = {t: s for t, s in fruchtbarkeit(ov_day, sigma_o).items() if t <= laenge}
    if n_prev == 0:   # fruchtbarer Zervixschleim (vor dem Eisprung) zeigt hohe Fruchtbarkeit direkt an
        for d, z in zeichen.items():
            t = (day_from_iso(d) - ref).days + 1
            if z.get("schleim") in SCHLEIM_FRUCHTBAR and 1 <= t <= min(laenge, ov_day + 1): stufen[t] = 2
    stufe = stufen.get(cd, 0)
    def spanne(mindest):
        tage = [t for t, s in stufen.items() if s >= mindest]
        return (_iso(ref + (min(tage) - 1) * tag), _iso(ref + (max(tage) - 1) * tag)) if tage else (None, None)
    moeglich_von, moeglich_bis = spanne(1)
    hoch_von, hoch_bis = spanne(2)
    next_period = ref + laenge * tag
    r = 0 if abgeschlossen else (1 if quelle else max(1, round(m["sigma_l"])))
    until_next = (next_period - today).days

    # Phase (Hormonverlauf) — die Fruchtbarkeit steht getrennt in 'fruchtbarkeit'
    dpo = (today - ov).days
    if cd <= period_len and cd <= ov_day - 6:
        phase = "menstrual"; phase_pos = cd
    elif -5 <= dpo <= 0:
        phase = "ovulation" if dpo == 0 else "fertile"; phase_pos = dpo + 6
    elif dpo > 0:
        phase = "pms" if until_next <= 3 else "lueal"; phase_pos = dpo + 1
    else:
        phase = "follikular"; phase_pos = cd - period_len

    # Überfällig = die nach der letzten DOKUMENTIERTEN Periode erwartete nächste ist ausgeblieben
    erwartet_doc = last_d + laenge_doc * tag
    ueberfaellig_tage = (today - erwartet_doc).days                     # erwarteter Tag = 0
    real_period_over = not abgeschlossen and n_prev > 0 and ueberfaellig_tage >= 1

    # Schwangerschaftstest — immer zum zuletzt EINGETRAGENEN Zyklus (nur solange er offen ist)
    test = None
    if not abgeschlossen:
        if best: ov_doc, sig_doc = best[0], best[1]
        else:    ov_doc, sig_doc = last_d + (eisprung_tag(used_avg, luteal) - 1) * tag, sigma_o
        ov_spaet = ov_doc + round(sig_doc) * tag
        frueh = ov_spaet + 10 * tag                  # hCG frühestens ~10 Tage nach dem Eisprung messbar
        r_doc = 1 if best else max(1, round(m["sigma_l"]))
        sicher = max(erwartet_doc + r_doc * tag, ov_spaet + 14 * tag)   # Periode auch spät erwartet ausgeblieben
        if today > ov_doc:
            test = {"frueh": _iso(frueh), "sicher": _iso(sicher),
                    "stand": "sicher" if today >= sicher else ("frueh" if today >= frueh else "spaeter")}

    energy_map = {"menstrual": 2, "follikular": min(4, 2 + max(0, phase_pos // 3)),
                  "ovulation": 5, "fertile": 4, "lueal": max(2, 4 - max(0, phase_pos - 6) // 3),
                  "pms": 1}
    txt = PHASE_TEXT[phase if phase != "fertile" else "ovulation"]
    hinweise = []
    if quelle and n_prev == 0 and today > ov:
        hinweise.append(f"✅ Eisprung bestätigt ({quelle}): um den {ov.day}.{ov.month}. — die Vorhersagen rechnen jetzt damit.")
    if stufe and sigma_o >= 3:
        hinweise.append("〰 Deine Zyklen schwanken stark — das fruchtbare Fenster ist deshalb breit und die "
                        "Spitzentage nur grob vorhersagbar. Ovulationstests (LH) aus der Drogerie machen es genauer.")
    if stufe and ziel == "kinderwunsch":
        hinweise.append("💞 Am besten klappt es mit Sex alle 1–2 Tage in den fruchtbaren Tagen — ganz ohne Stoppuhr.")
    if stufe and ziel == "verhuetung":
        hinweise.append("⚠️ Fruchtbare Tage: nicht ungeschützt — der Kalender allein ist keine sichere Verhütung.")
    if phase == "pms": hinweise.append("💠 PMS-Endspurt: Schlaf, Magnesium (Nüsse, Haferflocken, dunkle Schoki) und Geduld mit dem Körper.")
    if real_period_over:
        hinweise.append(f"⚠️ Periode seit {ueberfaellig_tage} {'Tag' if ueberfaellig_tage == 1 else 'Tagen'} überfällig "
                        "(gegenüber der Prognose). Ein paar Tage Schwankung sind normal.")
        if ueberfaellig_tage >= 14:
            hinweise.append("📝 War die Periode inzwischen da? Dann bitte im Profil nachtragen — sonst rechnet "
                            "die App mit angenommenen Zyklen weiter.")
    if n_prev == 0 and not letzter.get("end") and cd > 10:
        hinweise.append("🩸 Die letzte Periode hat noch kein Ende. Im Profil (Perioden-Historie ✏️) nachtragen — "
                        "dann lernt die App deine Blutungsdauer.")
    if cd == 1 and phase == "menstrual": hinweise.append("🆕 Zyklustag 1 — ein neuer Zyklus beginnt.")
    karte = [{"t": t, "p": t <= period_len, "f": stufen.get(t, 0), "o": t == ov_day}
             for t in range(1, max(laenge, cd) + 1)]
    return {
        "has_data": True, "cycle_day": cd, "phase": phase, "phase_title": txt["title"],
        "phase_emoji": txt["emoji"], "hormone": txt["hormone"], "energie": txt["energie"],
        "sport": txt["sport"], "power": txt["power"], "liebe": txt["liebe"],
        "energy_level": energy_map[phase], "ziel": ziel,
        "fertile": stufe > 0, "fruchtbarkeit": stufe,
        "fertile_start": moeglich_von, "fertile_end": moeglich_bis,
        "hoch_start": hoch_von, "hoch_end": hoch_bis,
        "ovulation_day": ov_day, "ovulation_date": _iso(ov), "eisprung_unsicher": max(1, round(sigma_o)),
        "eisprung_quelle": quelle if n_prev == 0 else None,
        "dpo": dpo if dpo > 0 else None,
        "cycle_start": _iso(ref), "cycle_ref": "dokumentiert" if n_prev == 0 else f"prognostiziert (+{n_prev})",
        "abgeschlossen": abgeschlossen, "zyklus_laenge": laenge,
        "next_period": _iso(next_period), "until_next": until_next,
        "next_period_frueh": _iso(next_period - r * tag), "next_period_spaet": _iso(next_period + r * tag),
        "avg_used": used_avg, "avg_measured": m["n"], "period_len": period_len, "luteal": luteal,
        "real_period_over": real_period_over, "test": test, "karte": karte,
        "hinweise": hinweise, "letzter_beginn": letzter["start"], "letztes_ende": letzter.get("end"),
    }

def month_grid(year, month, settings, cycles, today, zeichen=None):
    import calendar, datetime
    days = [d for d in calendar.Calendar().itermonthdates(year, month) if d.month == month]
    jetzt = compute_status(settings, cycles, today, zeichen)
    test = (jetzt.get("test") or {}) if jetzt.get("has_data") else {}
    et = jetzt.get("schwanger", {}).get("et") if jetzt.get("has_data") else None
    out = []
    for d in days:
        st = compute_status(settings, cycles, d, zeichen)
        item = {"date": _iso(d), "phase": None, "fertile": False, "fruchtbarkeit": 0, "period": False,
                "predicted_period": False, "ovulation": False, "cycle_day": None,
                "test": "sicher" if test.get("sicher") == _iso(d) else ("frueh" if test.get("frueh") == _iso(d) else None)}
        if st.get("schwanger"):
            item.update(schwanger=st["schwanger"]["ssw"], et=_iso(d) == et)
        elif st.get("has_data"):
            item.update(phase=st["phase"], fertile=st["fertile"], fruchtbarkeit=st["fruchtbarkeit"],
                        cycle_day=st["cycle_day"], ovulation=st["ovulation_date"] == item["date"],
                        eisprung_unsicher=st["eisprung_unsicher"], abgeschlossen=st["abgeschlossen"],
                        eisprung_quelle=st["eisprung_quelle"])
            for i, c in enumerate(cycles):           # echte Periodentage
                ende = c["end"] or c["start"]
                if not c["end"] and i == len(cycles) - 1:   # läuft noch: bis heute, höchstens übliche Dauer
                    ende = min(_iso(today), _iso(day_from_iso(c["start"]) + (st["period_len"] - 1) * datetime.timedelta(days=1)))
                if c["start"] <= item["date"] <= ende: item["period"] = True
            if st["phase"] == "menstrual" and not item["period"]: item["predicted_period"] = True
        out.append(item)
    return out

def get_zeichen(con, user_id):
    """Fruchtbarkeitszeichen (Temperatur, LH, Schleim) je Datum — nur für die Rechnung, nie an Mitlesende."""
    return {r["date"]: {"temp": r["temp"], "lh": r["lh"], "schleim": r["schleim"]} for r in con.execute(
        "SELECT date, temp, lh, schleim FROM day_logs WHERE user_id=? AND "
        "(temp IS NOT NULL OR lh IS NOT NULL OR schleim IS NOT NULL)", (user_id,))}

def arztbericht(u, today):
    """Druckbare Übersicht für die Frauenärztin (Drucken → als PDF speichern)."""
    import datetime, html
    from collections import Counter
    e = html.escape
    con = db(); s = get_settings(con, u["id"]); cycles = get_cycles(con, u["id"]); zeichen = get_zeichen(con, u["id"])
    seit = (today - datetime.timedelta(days=183)).isoformat()
    logs = con.execute("SELECT symptoms FROM day_logs WHERE user_id=? AND date>=?", (u["id"], seit)).fetchall()
    con.close()
    m = zyklus_modell(s, cycles, zeichen)
    de = lambda iso: f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso else "—"
    komma = lambda x: str(x).replace(".", ",")
    zeilen = []
    letzte = cycles[-13:]
    for i, c in enumerate(letzte):
        nxt = letzte[i + 1]["start"] if i + 1 < len(letzte) else None
        laenge = (day_from_iso(nxt) - day_from_iso(c["start"])).days if nxt else None
        dauer = (day_from_iso(c["end"]) - day_from_iso(c["start"])).days + 1 if c.get("end") else None
        ov = eisprung_aus_zeichen(zeichen, day_from_iso(c["start"]),
                                  (day_from_iso(nxt) - datetime.timedelta(days=1)) if nxt else today) if zeichen else None
        lut = (day_from_iso(nxt) - ov[0]).days if ov and nxt else None
        zeilen.append(f"<tr><td>{de(c['start'])}</td><td>{dauer or '—'}</td><td>{laenge or 'läuft'}</td>"
                      f"<td>{e(de(ov[0].isoformat()) + ' (' + ov[2] + ')') if ov else '—'}</td><td>{lut or '—'}</td></tr>")
    laengen = m["laengen"]
    sym = Counter(x for r in logs for x in json.loads(r["symptoms"] or "[]"))
    sym_txt = ", ".join(f"{e(k)} ({v}×)" for k, v in sym.most_common(10)) or "keine notiert"
    kv = [("Dokumentierte Perioden", str(len(cycles))),
          ("Zykluslänge", f"Ø {komma(round(sum(laengen) / len(laengen), 1))} Tage, Spanne {min(laengen)}–{max(laengen)} Tage"
                          + (f", Streuung ± {komma(round(m['sd'], 1))} Tage" if m["n"] >= 3 else "") if laengen else "noch kein abgeschlossener Zyklus"),
          ("Blutungsdauer", f"Ø {m['period_len']} Tage" + ("" if m["period_len_gelernt"] else " (Angabe, nicht gemessen)")),
          ("Gelbkörperphase", f"{m['luteal']} Tage" + (f" (gemessen in {m['luteal_gemessen']} Zyklen über LH-Test/Temperatur)"
                                                       if m["luteal_gemessen"] else " (Annahme)")),
          ("Häufigste Symptome (6 Monate)", sym_txt)]
    if s.get("schwanger_seit"):
        st = schwanger_status(s, cycles, zeichen, today, m)
        kv.insert(0, ("Schwangerschaft", f"SSW {st['ssw']} · errechneter Termin {de(st['et'])} ({e(st['et_grundlage'])})"))
    kv_html = "".join(f"<tr><th>{e(k)}</th><td>{v}</td></tr>" for k, v in kv)
    return f"""<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Zyklusbericht {e(u['display_name'])}</title>
<style>body{{font:15px/1.45 system-ui,sans-serif;color:#222;max-width:820px;margin:24px auto;padding:0 16px}}
h1{{font-size:1.4rem;margin:0}} .sub{{color:#666;margin:4px 0 18px}} table{{border-collapse:collapse;width:100%;margin:8px 0 18px}}
th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #ddd;vertical-align:top}} th{{width:34%;font-weight:600}}
.tab th{{width:auto;background:#f4f1f8}} .tab{{font-size:.88rem}} .rollen{{overflow-x:auto}} .hinweis{{font-size:.85rem;color:#555}} button{{font:inherit;padding:8px 16px;margin-bottom:16px}}
@media print{{button{{display:none}} body{{margin:0}}}}</style></head><body>
<button id="drucken">🖨 Drucken / als PDF speichern</button>
<h1>Zyklusbericht — {e(u['display_name'])}</h1>
<p class="sub">Stand {de(today.isoformat())} · aus der Zyklus-App (eigene Einträge)</p>
<table>{kv_html}</table>
<h2 style="font-size:1.1rem">Letzte Zyklen</h2>
<div class="rollen"><table class="tab"><tr><th>Beginn</th><th>Blutung (Tage)</th><th>Zykluslänge</th><th>Eisprung (bestätigt)</th><th>Lutealphase</th></tr>
{''.join(reversed(zeilen)) or '<tr><td colspan="5">noch keine Einträge</td></tr>'}</table></div>
<p class="hinweis">Zykluslänge = Tage vom 1. Blutungstag bis zum nächsten. Eisprung nur, wenn per LH-Test oder
Basaltemperatur (vereinfachte 3-über-6-Regel) bestätigt; sonst nicht angegeben. Selbst erfasste Daten, keine Diagnose.</p>
<script src="../../bericht.js"></script></body></html>"""

# ---------------------------------------------------------------- HTTP-Helfer
class HttpError(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def require_user(h):
    tok = h.cookies.get("zyklus")
    if not tok: raise HttpError(401, "bitte anmelden")
    con = db()
    row = con.execute("SELECT u.id, u.username, u.display_name, u.role FROM sessions s JOIN users u ON u.id=s.user_id "
                      "WHERE s.token=? AND s.expires>?", (tok, time.time())).fetchone()
    con.close()
    if not row: raise HttpError(401, "Sitzung abgelaufen")
    return dict(row)

def require_admin(h):
    u = require_user(h)
    if u.get("role") != "admin": raise HttpError(403, "nur für Admins")
    return u

def sichtbar_fuer(con, user_id):
    """Zyklen, die user_id dank Freigabe mitlesen darf."""
    return [dict(r) for r in con.execute(
        "SELECT u.id, u.display_name, f.created AS seit FROM freigaben f JOIN users u ON u.id=f.owner_id "
        "WHERE f.viewer_id=? ORDER BY u.display_name", (user_id,))]

def wessen_zyklus(u, q):
    """Lese-Endpunkte: ?von=ID zeigt den Zyklus einer anderen Person — nur mit gültiger Freigabe.
    Wird bei JEDER Anfrage geprüft, ein Zurücknehmen wirkt also sofort. → (owner_id, Anzeigename, fremd)"""
    von = (q.get("von") or [""])[0]
    if not von or von == str(u["id"]): return u["id"], u["display_name"], False
    if not von.isdigit(): raise HttpError(400, "von=ID erwartet")
    con = db()
    r = con.execute("SELECT u.id, u.display_name FROM freigaben f JOIN users u ON u.id=f.owner_id "
                    "WHERE f.owner_id=? AND f.viewer_id=?", (int(von), u["id"])).fetchone()
    con.close()
    if not r: raise HttpError(403, "Keine Freigabe (mehr) für diesen Zyklus")
    return r["id"], r["display_name"], True

def freigabe_link_pruefen(con, tok):
    """Gültiger Freigabe-Link → Zeile mit owner_id + Name, sonst None."""
    if not tok or len(tok) > 64: return None
    return con.execute("SELECT l.id, l.owner_id, u.display_name FROM freigabe_links l "
                       "JOIN users u ON u.id=l.owner_id WHERE l.hash=? AND l.expires>?",
                       (hashlib.sha256(tok.encode()).hexdigest(), time.time())).fetchone()

def konto_loeschen(con, uid):
    """Konto + ALLE seine Daten (Perioden, Notizen, Zeichen, Einstellungen, Sitzungen, Freigaben, Push)."""
    con.execute("DELETE FROM freigaben WHERE owner_id=? OR viewer_id=?", (uid, uid))
    con.execute("DELETE FROM push_gesendet WHERE user_id=? OR fuer_id=?", (uid, uid))
    for sql in ("DELETE FROM freigabe_links WHERE owner_id=?", "DELETE FROM sessions WHERE user_id=?",
                "DELETE FROM setup_links WHERE user_id=?", "DELETE FROM settings WHERE user_id=?",
                "DELETE FROM cycles WHERE user_id=?", "DELETE FROM day_logs WHERE user_id=?",
                "DELETE FROM push_abos WHERE user_id=?", "DELETE FROM push_einst WHERE user_id=?",
                "UPDATE invites SET used_by=NULL WHERE used_by=?", "DELETE FROM users WHERE id=?"):
        con.execute(sql, (uid,))

def konto_daten_pruefen(username, display, pw, pw2):
    if not re.fullmatch(r"[a-z0-9_.-]{3,20}", username):
        raise HttpError(400, "Username: 3–20 Zeichen, nur Buchstaben, Zahlen, . _ -")
    if len(display) < 2 or len(display) > 40: raise HttpError(400, "Name: 2–40 Zeichen")
    if len(pw) < 8: raise HttpError(400, "Passwort zu kurz (mind. 8 Zeichen)")
    if pw != pw2: raise HttpError(400, "Passwörter stimmen nicht überein")

def offene_anfragen(con):
    """Unbeantwortete Zugangsanfragen (abgelaufene werden dabei entfernt)."""
    con.execute("DELETE FROM anfragen WHERE created < ?", (time.time() - ANFRAGE_TTL,)); con.commit()
    return [dict(r) for r in con.execute(
        "SELECT id, username, display_name, nachricht, created FROM anfragen ORDER BY created")]

def bremse_aufraeumen(liste, sekunden):
    """Brems-Listen (IP → Zeitpunkte) nicht endlos wachsen lassen: alte Adressen ab 5000 Einträgen entfernen."""
    if len(liste) < 5000: return
    grenze = time.time() - sekunden
    for ip, zeiten in list(liste.items()):
        if not zeiten or zeiten[-1] < grenze: liste.pop(ip, None)

def push_wecken():
    """Sendedienst sofort laufen lassen (systemd-Pfad-Unit beobachtet diese Datei)."""
    try:
        with open(os.path.join(PUSH_DIR, "push-jetzt"), "w") as f: f.write(str(time.time()))
    except OSError: pass

def push_einst_lesen(con, uid):
    """Erinnerungs-Einstellungen eines Kontos, fehlende Werte aus PUSH_VORGABE."""
    e = con.execute("SELECT * FROM push_einst WHERE user_id=?", (uid,)).fetchone()
    e = dict(e) if e else {}
    return {k: (e[k] if e.get(k) is not None else v) for k, v in PUSH_VORGABE.items()}

def get_settings(con, user_id):
    s = con.execute("SELECT * FROM settings WHERE user_id=?", (user_id,)).fetchone()
    if not s:
        con.execute("INSERT INTO settings(user_id) VALUES(?)", (user_id,)); con.commit()
        s = con.execute("SELECT * FROM settings WHERE user_id=?", (user_id,)).fetchone()
    return dict(s)

def get_cycles(con, user_id):
    rows = con.execute("SELECT start, end FROM cycles WHERE user_id=? ORDER BY start", (user_id,)).fetchall()
    return [dict(r) for r in rows]

# ---------------------------------------------------------------- Handler
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json",
        ".png": "image/png", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml"}

class H(BaseHTTPRequestHandler):
    server_version = "ZyklusPWA/1.0"

    @property
    def cookies(self):
        c = SimpleCookie()
        c.load(self.headers.get("Cookie") or "")
        return {k: v.value for k, v in c.items()}

    def log_message(self, fmt, *args):  # leise
        pass

    def client_ip(self):
        """Echte Absenderadresse: hinter dem eigenen Proxy aus X-Forwarded-For (letzter Eintrag)."""
        ip = self.client_address[0]
        if TRUSTED_PROXY and ip == TRUSTED_PROXY:
            xff = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
            if xff: return xff
        return ip

    def cookie_path(self):
        """Cookie nur für den eigenen Unterpfad (sonst ginge es an alle Dienste der Domain)."""
        p = ""
        if TRUSTED_PROXY and self.client_address[0] == TRUSTED_PROXY:
            p = (self.headers.get("X-Forwarded-Prefix") or "").rstrip("/")
            if not re.fullmatch(r"(/[A-Za-z0-9_-]+)*", p): p = ""
        return p + "/"

    def is_https(self):
        return bool(TRUSTED_PROXY and self.client_address[0] == TRUSTED_PROXY
                    and self.headers.get("X-Forwarded-Proto") == "https")

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        super().end_headers()

    # ---- Utilities
    def _send(self, code, body=b"", ctype="application/json; charset=utf-8", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def json(self, obj, code=200, headers=None):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), headers=headers)

    def body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise HttpError(400, "ungültige Länge")
        if n > MAX_BODY: raise HttpError(413, "Anfrage zu groß")
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            raise HttpError(400, "ungültiges JSON")
        if not isinstance(b, dict): raise HttpError(400, "JSON-Objekt erwartet")
        return b

    def _write_ok(self):
        # CSRF-Bremse: schreibt nur, wenn unser JS den Header mitschickt
        return self.headers.get("X-Requested-With") == "zyklus-app"

    # ---- Routing
    def do_GET(self):  self.route("GET")
    def do_POST(self): self.route("POST")
    def do_DELETE(self): self.route("DELETE")

    def route(self, meth):
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/"):
                return self.api(meth, path)
            return self.static(path)
        except HttpError as e:
            return self.json({"fehler": e.msg}, e.code)
        except Exception as e:
            import traceback; traceback.print_exc()   # Einzelheiten nur ins Protokoll, nicht zum Browser
            return self.json({"fehler": "interner Fehler"}, 500)

    def static(self, path):
        # Alle Verweise der Oberfläche sind relativ: die App läuft auch unter einem Unterpfad
        # (z. B. example.org/zyklus/, der Proxy entfernt das Präfix).
        if path == "/":
            path = "/index.html"
        fp = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not fp.startswith(STATIC + os.sep) or not os.path.isfile(fp):
            return self._send(404, b"nicht gefunden", "text/plain")
        with open(fp, "rb") as f: data = f.read()
        ext = os.path.splitext(fp)[1]
        hdr = {}
        if ext in (".js", ".css", ".png"): hdr["Cache-Control"] = "public, max-age=300"
        self._send(200, data, MIME.get(ext, "application/octet-stream"), hdr)

    # ---- API
    def api(self, meth, path):
        q = parse_qs(urlparse(self.path).query)
        import datetime
        today = datetime.date.today()
        # Jeder Schreibzugriff — auch Anmelden, Registrieren, Anfragen — nur mit dem Header unserer App.
        # Fremde Seiten können ihn nicht setzen (sonst Login-CSRF: Einträge landeten im Konto des Angreifers).
        if meth in ("POST", "DELETE") and not self._write_ok():
            raise HttpError(403, "Schreibzugriff nur aus der App")

        if (meth, path) == ("GET", "/api/invite-status"):
            code = (q.get("code") or [""])[0].strip().upper()
            con = db()
            inv = con.execute("SELECT used_by, created FROM invites WHERE code=?", (code,)).fetchone()
            con.close()
            if not inv: return self.json({"gültig": False, "grund": "ungültig"})
            if inv["used_by"] is not None: return self.json({"gültig": False, "grund": "benutzt"})
            if time.time() - (inv["created"] or 0) > INVITE_TTL:
                return self.json({"gültig": False, "grund": "abgelaufen"})
            return self.json({"gültig": True})

        if (meth, path) == ("POST", "/api/register"):
            b = self.body()
            code = (b.get("code") or "").strip().upper()
            username = (b.get("username") or "").strip().lower()
            display = (b.get("display_name") or "").strip()
            pw = b.get("password") or ""
            pw2 = b.get("password2") or ""
            if not code: raise HttpError(400, "Einladungscode fehlt")
            konto_daten_pruefen(username, display, pw, pw2)
            con = db()
            if con.execute("SELECT 1 FROM anfragen WHERE username=?", (username,)).fetchone():
                con.close(); raise HttpError(409, "Dieser Username ist schon vergeben")
            inv = con.execute("SELECT code, used_by, created FROM invites WHERE code=?", (code,)).fetchone()
            if not inv: raise HttpError(404, "Einladungscode ungültig")
            if inv["used_by"] is not None: raise HttpError(409, "Dieser Code wurde schon benutzt")
            if time.time() - (inv["created"] or 0) > INVITE_TTL:
                con.close(); raise HttpError(410, "Dieser Einladungslink ist abgelaufen (30 Tage) — bitte neu anfordern")
            salt, h = hash_pw(pw)
            try:
                cur = con.execute("INSERT INTO users(username,display_name,salt,hash,role,created) VALUES(?,?,?,?,?,?)",
                                  (username, display, salt, h, "user", time.time()))
            except sqlite3.IntegrityError:
                con.close(); raise HttpError(409, "Dieser Username ist schon vergeben")
            uid = cur.lastrowid
            con.execute("UPDATE invites SET used_by=?, used_at=? WHERE code=?", (uid, time.time(), code))
            con.execute("INSERT INTO settings(user_id) VALUES(?)", (uid,))
            con.commit(); con.close()
            return self._login(uid, display)

        if (meth, path) == ("GET", "/api/setup-status"):
            con = db(); r = setup_link_pruefen(con, (q.get("token") or [""])[0]); con.close()
            return self.json({"gültig": bool(r), "username": r["username"] if r else None})

        if (meth, path) == ("POST", "/api/setup"):
            b = self.body()
            neu, neu2 = b.get("neu") or "", b.get("neu2") or ""
            con = db()
            r = setup_link_pruefen(con, b.get("token") or "")
            if not r: con.close(); raise HttpError(410, "Link ungültig, schon benutzt oder abgelaufen")
            if len(neu) < 8: con.close(); raise HttpError(400, "Passwort zu kurz (mind. 8 Zeichen)")
            if neu != neu2: con.close(); raise HttpError(400, "Passwörter stimmen nicht überein")
            salt, h = hash_pw(neu)
            con.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (salt, h, r["id"]))
            con.execute("DELETE FROM setup_links WHERE user_id=?", (r["id"],))
            con.execute("DELETE FROM sessions WHERE user_id=?", (r["id"],))
            name = con.execute("SELECT display_name FROM users WHERE id=?", (r["id"],)).fetchone()[0]
            con.commit(); con.close()
            return self._login(r["id"], name)

        if (meth, path) == ("POST", "/api/anfrage"):
            # Zugang anfragen ohne Einladung — der Admin nimmt an oder lehnt ab
            ip = self.client_ip(); now = time.time()
            zeiten = [z for z in anfrage_zeiten.get(ip, []) if now - z < 3600]
            if len(zeiten) >= 3: raise HttpError(429, "Zu viele Anfragen — bitte später noch einmal")
            b = self.body()
            username = (b.get("username") or "").strip().lower()
            display = (b.get("display_name") or "").strip()
            pw, pw2 = b.get("password") or "", b.get("password2") or ""
            nachricht = (b.get("nachricht") or "").strip()[:300] or None
            konto_daten_pruefen(username, display, pw, pw2)
            con = db()
            if len(offene_anfragen(con)) >= MAX_OFFENE_ANFRAGEN:
                con.close(); raise HttpError(503, "Gerade sind zu viele Anfragen offen — bitte später noch einmal")
            if con.execute("SELECT 1 FROM users WHERE username=? UNION SELECT 1 FROM anfragen WHERE username=?",
                           (username, username)).fetchone():
                con.close(); raise HttpError(409, "Dieser Username ist schon vergeben")
            salt, h = hash_pw(pw)
            con.execute("INSERT INTO anfragen(username,display_name,salt,hash,nachricht,created) VALUES(?,?,?,?,?,?)",
                        (username, display, salt, h, nachricht, now))
            con.commit(); con.close()
            zeiten.append(now); anfrage_zeiten[ip] = zeiten; bremse_aufraeumen(anfrage_zeiten, 3600)
            print(f"Zugangsanfrage von {username}", flush=True)
            push_wecken()
            return self.json({"ok": True})

        if (meth, path) == ("POST", "/api/login"):
            ip = self.client_ip()
            now = time.time()
            versuche = [t for t in login_attempts.get(ip, []) if now - t < 300]
            if len(versuche) >= 8: raise HttpError(429, "zu viele Fehlversuche — 5 Minuten warten")
            b = self.body()
            con = db()
            u = con.execute("SELECT * FROM users WHERE username=?",
                            ((b.get("username") or "").strip().lower(),)).fetchone()
            con.close()
            if not u or not check_pw(b.get("password") or "", u["salt"], u["hash"]):
                con = db()
                a = con.execute("SELECT salt, hash FROM anfragen WHERE username=?",
                                ((b.get("username") or "").strip().lower(),)).fetchone()
                con.close()
                if not u and a and check_pw(b.get("password") or "", a["salt"], a["hash"]):
                    raise HttpError(403, "Deine Anfrage wartet noch auf die Bestätigung durch den Admin 📨")
                versuche.append(now); login_attempts[ip] = versuche; bremse_aufraeumen(login_attempts, 300)
                raise HttpError(401, "Username oder Passwort falsch")
            return self._login(u["id"], u["display_name"])

        if (meth, path) == ("POST", "/api/logout"):
            tok = self.cookies.get("zyklus")
            if tok:
                con = db(); con.execute("DELETE FROM sessions WHERE token=?", (tok,)); con.commit(); con.close()
            return self.json({"ok": True}, headers={"Set-Cookie": f"zyklus=; Path={self.cookie_path()}; Max-Age=0; "
                                                     "HttpOnly; SameSite=Lax" + ("; Secure" if self.is_https() else "")})

        if (meth, path) == ("POST", "/api/password"):
            u = require_user(self)
            b = self.body()
            old = b.get("alt") or b.get("old") or ""
            neu = b.get("neu") or b.get("new") or ""
            neu2 = b.get("neu2") if b.get("neu2") is not None else b.get("new2")
            con = db()
            row = con.execute("SELECT salt, hash FROM users WHERE id=?", (u["id"],)).fetchone()
            if not row or not check_pw(old, row["salt"], row["hash"]):
                con.close(); raise HttpError(401, "Aktuelles Passwort falsch")
            if len(neu) < 8:
                con.close(); raise HttpError(400, "Neues Passwort zu kurz (mind. 8 Zeichen)")
            if neu != neu2:
                con.close(); raise HttpError(400, "Die neuen Passwörter stimmen nicht überein")
            salt, h = hash_pw(neu)
            con.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (salt, h, u["id"]))
            # alle anderen Sitzungen abmelden, diese hier behalten
            tok = self.cookies.get("zyklus")
            con.execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (u["id"], tok or ""))
            con.commit(); con.close()
            return self.json({"ok": True})

        if (meth, path) == ("GET", "/api/me"):
            u = require_user(self)
            con = db(); s = get_settings(con, u["id"]); sicht = sichtbar_fuer(con, u["id"])
            offen = len(offene_anfragen(con)) if u["role"] == "admin" else 0
            con.close()
            return self.json({"user": u, "settings": s, "onboarded": bool(s["onboarded"]),
                              "selbst_eintragen": s["selbst_eintragen"] != 0, "sichtbar": sicht,
                              "anfragen_offen": offen})

        # ---- alles unterhalb braucht Login ----
        # Schreib-Endpunkte arbeiten immer nur mit den EIGENEN Daten (u["id"]); fremde Zyklen
        # gibt es ausschließlich lesend über ?von=ID (wessen_zyklus).
        u = require_user(self)

        # ---- Freigaben: eigenen Zyklus zeigen / fremde mitlesen ----
        if (meth, path) == ("GET", "/api/freigaben"):
            con = db()
            meine = [dict(r) for r in con.execute(
                "SELECT u.id, u.display_name, f.created AS seit FROM freigaben f JOIN users u ON u.id=f.viewer_id "
                "WHERE f.owner_id=? ORDER BY f.created", (u["id"],))]
            offen = [dict(r) for r in con.execute(
                "SELECT id, fuer, created, expires FROM freigabe_links WHERE owner_id=? AND expires>? "
                "ORDER BY created", (u["id"], time.time()))]
            sicht = sichtbar_fuer(con, u["id"]); con.close()
            return self.json({"meine": meine, "offen": offen, "sichtbar": sicht})

        if (meth, path) == ("POST", "/api/freigabe/link"):
            fuer = (self.body().get("fuer") or "").strip()[:40] or None
            con = db()
            con.execute("DELETE FROM freigabe_links WHERE expires<?", (time.time(),))
            n = con.execute("SELECT COUNT(*) FROM freigabe_links WHERE owner_id=?", (u["id"],)).fetchone()[0]
            if n >= MAX_OFFENE_LINKS:
                con.close(); raise HttpError(409, f"Schon {n} offene Links — erst einen zurückziehen")
            tok = secrets.token_urlsafe(24)
            ablauf = time.time() + FREIGABE_TTL
            con.execute("INSERT INTO freigabe_links(hash,owner_id,fuer,created,expires) VALUES(?,?,?,?,?)",
                        (hashlib.sha256(tok.encode()).hexdigest(), u["id"], fuer, time.time(), ablauf))
            con.commit(); con.close()
            return self.json({"token": tok, "expires": ablauf})

        if (meth, path) == ("DELETE", "/api/freigabe/link"):
            lid = (q.get("id") or [""])[0]
            con = db()
            cur = con.execute("DELETE FROM freigabe_links WHERE id=? AND owner_id=?",
                              (int(lid) if lid.isdigit() else -1, u["id"]))
            con.commit(); con.close()
            if cur.rowcount == 0: raise HttpError(404, "Link nicht gefunden")
            return self.json({"ok": True})

        if (meth, path) == ("GET", "/api/freigabe/status"):
            # Nur ansehen, verbraucht nichts (Linkvorschau in Messengern)
            con = db(); r = freigabe_link_pruefen(con, (q.get("token") or [""])[0])
            schon = bool(r) and bool(con.execute("SELECT 1 FROM freigaben WHERE owner_id=? AND viewer_id=?",
                                                 (r["owner_id"], u["id"])).fetchone())
            con.close()
            if not r: return self.json({"gültig": False})
            return self.json({"gültig": True, "von": r["display_name"], "eigener": r["owner_id"] == u["id"],
                              "schon": schon})

        if (meth, path) == ("POST", "/api/freigabe/annehmen"):
            con = db(); r = freigabe_link_pruefen(con, self.body().get("token") or "")
            if not r: con.close(); raise HttpError(410, "Link ungültig, schon benutzt, zurückgezogen oder abgelaufen")
            if r["owner_id"] == u["id"]:
                con.close(); raise HttpError(409, "Das ist dein eigener Freigabe-Link — schick ihn weiter")
            con.execute("INSERT OR IGNORE INTO freigaben(owner_id,viewer_id,created) VALUES(?,?,?)",
                        (r["owner_id"], u["id"], time.time()))
            con.execute("DELETE FROM freigabe_links WHERE id=?", (r["id"],))
            con.commit(); con.close()
            return self.json({"ok": True, "von": {"id": r["owner_id"], "display_name": r["display_name"]}})

        if (meth, path) == ("DELETE", "/api/freigabe"):
            # wer=ID: Zyklus-Person nimmt die Freigabe für ID zurück; von=ID: Mitlesende*r hört auf
            wer, von = (q.get("wer") or [""])[0], (q.get("von") or [""])[0]
            if wer.isdigit(): owner, viewer = u["id"], int(wer)
            elif von.isdigit(): owner, viewer = int(von), u["id"]
            else: raise HttpError(400, "wer=ID oder von=ID erwartet")
            con = db()
            cur = con.execute("DELETE FROM freigaben WHERE owner_id=? AND viewer_id=?", (owner, viewer))
            con.commit(); con.close()
            if cur.rowcount == 0: raise HttpError(404, "Freigabe nicht gefunden")
            return self.json({"ok": True})

        if (meth, path) == ("POST", "/api/settings"):
            b = self.body()
            oid = u["id"]; con = db(); s = get_settings(con, oid)
            def clamp(v, lo, hi, alt):
                try: v = int(v)
                except Exception: return alt
                return max(lo, min(hi, v))
            # deutsche und englische Feldnamen erlaubt
            cyc = b.get("avg_cycle") if b.get("avg_cycle") is not None else b.get("zykluslaenge")
            if cyc is None and b.get("zyklus_min") is not None and b.get("zyklus_max") is not None:
                try: cyc = (int(b["zyklus_min"]) + int(b["zyklus_max"])) / 2
                except Exception: cyc = None
            blut = b.get("period_len") if b.get("period_len") is not None else b.get("blutungstage")
            lut = b.get("luteal") if b.get("luteal") is not None else b.get("lutealphase")
            selbst = s["selbst_eintragen"] if b.get("selbst_eintragen") is None else (1 if b["selbst_eintragen"] else 0)
            ziel = b.get("ziel") if b.get("ziel") in ZIELE else s["ziel"]
            con.execute("UPDATE settings SET avg_cycle=?, period_len=?, luteal=?, selbst_eintragen=?, ziel=?, onboarded=1 "
                        "WHERE user_id=?",
                        (clamp(cyc, 20, 45, s["avg_cycle"]),
                         clamp(blut, 2, 10, s["period_len"]),
                         clamp(lut, 10, 16, s["luteal"]), selbst, ziel, oid))
            con.commit(); con.close()
            return self.json({"ok": True})

        if (meth, path) == ("POST", "/api/period"):
            b = self.body()
            start = b.get("start") or today.isoformat()
            end = b.get("end") or b.get("ende") or None
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", start): raise HttpError(400, "Datum ungültig")
            if end and not re.match(r"^\d{4}-\d{2}-\d{2}$", end): raise HttpError(400, "Datum ungültig")
            if end and end < start: raise HttpError(400, "Ende vor Beginn")
            con = db()
            con.execute("INSERT INTO cycles(user_id,start,end) VALUES(?,?,?) "
                        "ON CONFLICT(user_id,start) DO UPDATE SET end=excluded.end",
                        (u["id"], start, end))
            con.execute("UPDATE settings SET onboarded=1 WHERE user_id=?", (u["id"],))
            con.commit(); con.close()
            return self.json({"ok": True})

        if (meth, path) == ("DELETE", "/api/period"):
            start = (q.get("start") or [""])[0]
            con = db(); con.execute("DELETE FROM cycles WHERE user_id=? AND start=?", (u["id"], start))
            con.commit(); con.close()
            return self.json({"ok": True})

        if (meth, path) == ("GET", "/api/periods"):
            oid, _, _ = wessen_zyklus(u, q)
            con = db()
            rows = con.execute("SELECT * FROM cycles WHERE user_id=? ORDER BY start DESC LIMIT 24", (oid,)).fetchall()
            con.close()
            return self.json({"perioden": [dict(r) for r in rows]})

        if (meth, path) == ("POST", "/api/log"):
            b = self.body()
            d = b.get("date") or b.get("datum") or today.isoformat()
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", d): raise HttpError(400, "Datum ungültig")
            syms = b.get("symptoms") if b.get("symptoms") is not None else b.get("symptome") or []
            if not isinstance(syms, list): syms = []
            mood_raw = b.get("mood") if b.get("mood") is not None else b.get("stimmung")
            mood = (mood_raw or "")[:40] or None
            en_raw = b.get("energy") if b.get("energy") is not None else b.get("energie")
            try: energy = int(en_raw) if en_raw is not None else None
            except Exception: energy = None
            if energy is not None: energy = max(1, min(5, energy))
            note_raw = b.get("note") if b.get("note") is not None else b.get("kommentar")
            note = (note_raw or "")[:500] or None
            try: temp = round(float(str(b.get("temp")).replace(",", ".")), 2) if b.get("temp") not in (None, "") else None
            except ValueError: raise HttpError(400, "Temperatur ungültig")
            if temp is not None and not 34.5 <= temp <= 39.5: raise HttpError(400, "Temperatur bitte in °C (34,5–39,5)")
            lh = b.get("lh") if b.get("lh") in ("negativ", "positiv") else None
            schleim = b.get("schleim") if b.get("schleim") in SCHLEIM else None
            con = db()
            con.execute("INSERT INTO day_logs(user_id,date,symptoms,mood,energy,note,temp,lh,schleim) VALUES(?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(user_id,date) DO UPDATE SET symptoms=excluded.symptoms, "
                        "mood=excluded.mood, energy=excluded.energy, note=excluded.note, "
                        "temp=excluded.temp, lh=excluded.lh, schleim=excluded.schleim",
                        (u["id"], d, json.dumps(syms[:20], ensure_ascii=False), mood, energy, note, temp, lh, schleim))
            con.commit(); con.close()
            return self.json({"ok": True})

        if (meth, path) == ("GET", "/api/today"):
            oid, name, fremd = wessen_zyklus(u, q)
            con = db(); s = get_settings(con, oid); cycles = get_cycles(con, oid); zeichen = get_zeichen(con, oid)
            # Notizen/Symptome/Zeichen bleiben privat — Mitlesende bekommen nur die Zyklusdaten
            log = None if fremd else con.execute("SELECT * FROM day_logs WHERE user_id=? AND date=?",
                                                 (oid, today.isoformat())).fetchone()
            con.close()
            st = compute_status(s, cycles, today, zeichen)
            st["log"] = dict(log) if log else None
            if st["log"]: st["log"]["symptoms"] = json.loads(st["log"]["symptoms"] or "[]")
            st["fremd"] = fremd
            st["zyklus_person"] = name
            return self.json(st)

        if (meth, path) == ("GET", "/api/calendar"):
            oid, _, fremd = wessen_zyklus(u, q)
            ym = (q.get("monat") or q.get("month") or [today.strftime("%Y-%m")])[0]
            if not re.match(r"^\d{4}-\d{2}$", ym): raise HttpError(400, "monat=YYYY-MM erwartet")
            con = db(); s = get_settings(con, oid); cycles = get_cycles(con, oid); zeichen = get_zeichen(con, oid)
            logs = {} if fremd else {r["date"]: dict(r) for r in con.execute(
                "SELECT * FROM day_logs WHERE user_id=?", (oid,))}
            con.close()
            grid = month_grid(int(ym[:4]), int(ym[5:]), s, cycles, today, zeichen)
            for g in grid:
                lg = logs.get(g["date"])
                g["has_log"] = bool(lg)
                if lg:
                    lg = dict(lg); lg["symptoms"] = json.loads(lg["symptoms"] or "[]"); g["log"] = lg
            return self.json({"monat": ym, "tage": grid})

        if (meth, path) == ("GET", "/api/stats"):
            oid, _, fremd = wessen_zyklus(u, q)
            con = db(); s = get_settings(con, oid); cycles = get_cycles(con, oid); zeichen = get_zeichen(con, oid)
            con.close()
            m = zyklus_modell(s, cycles, zeichen)
            laengen = m["laengen"]
            dauer = [(day_from_iso(c["end"]) - day_from_iso(c["start"])).days + 1
                     for c in cycles if c.get("end")]
            sigma_o = (m["sigma_l"] ** 2 + SIGMA_LUTEAL ** 2) ** 0.5
            stufen = fruchtbarkeit(eisprung_tag(m["avg"], m["luteal"]), sigma_o)
            out = {"zyklen": len(cycles), "laengen": laengen[-12:],
                   "genutzt": m["avg"], "aus_echten": m["n"] > 0, "ausreisser": m["ausreisser"],
                   "mittel": round(sum(laengen) / len(laengen), 1) if laengen else None,
                   "min": min(laengen) if laengen else None, "max": max(laengen) if laengen else None,
                   "schwankung": (max(laengen) - min(laengen)) if laengen else None,
                   "dauer_mittel": round(sum(dauer) / len(dauer), 1) if dauer else None,
                   "periode_genutzt": m["period_len"], "periode_gelernt": m["period_len_gelernt"],
                   "eisprung_unsicher": round(sigma_o),
                   "luteal_genutzt": m["luteal"], "luteal_gemessen": m["luteal_gemessen"],
                   "fenster_tage": len(stufen), "hoch_tage": sum(1 for v in stufen.values() if v == 2),
                   "einstellungen": s}
            if m["n"] >= 3:
                # Standardabweichung der genutzten Zyklen (ohne Ausreißer), in Tagen
                out["regelmaessig"] = "gut" if m["sd"] <= 2 else ("mittel" if m["sd"] <= 4 else "schwankend")
                out["streuung"] = round(m["sd"], 1)
            # Auffälligkeiten, die man ärztlich ansehen lassen sollte (Richtwerte der Gynäkologie)
            auff = []
            if m["n"] >= 3 and m["avg"] < 21: auff.append("Zyklen im Schnitt kürzer als 21 Tage")
            if m["n"] >= 3 and m["avg"] > 35: auff.append("Zyklen im Schnitt länger als 35 Tage")
            if m["n"] >= 3 and m["sd"] > 7: auff.append("Zykluslänge schwankt um mehr als eine Woche")
            if len(dauer) >= 2 and sum(dauer) / len(dauer) > 8: auff.append("Blutung dauert im Schnitt länger als 8 Tage")
            out["auffaellig"] = auff
            # Temperaturkurve des laufenden Zyklus — Rohwerte nur für die Person selbst
            if not fremd and cycles:
                st = compute_status(s, cycles, today, zeichen)
                beginn = cycles[-1]["start"]
                punkte = [{"date": d, "cd": (day_from_iso(d) - day_from_iso(beginn)).days + 1, **z}
                          for d, z in sorted(zeichen.items()) if beginn <= d <= today.isoformat()]
                if punkte:
                    out["kurve"] = {"beginn": beginn, "punkte": punkte, "eisprung": st.get("ovulation_date"),
                                    "quelle": st.get("eisprung_quelle"), "laenge": st.get("zyklus_laenge")}
            return self.json(out)

        # ---- Schwangerschaft (eigener Zyklus) ----
        if (meth, path) == ("POST", "/api/schwanger"):
            b = self.body()
            con = db()
            if b.get("an"):
                seit = b.get("seit")
                if not seit:
                    r = con.execute("SELECT start FROM cycles WHERE user_id=? ORDER BY start DESC LIMIT 1", (u["id"],)).fetchone()
                    seit = r["start"] if r else None
                if not seit or not re.match(r"^\d{4}-\d{2}-\d{2}$", seit) or seit > today.isoformat() or \
                   (today - day_from_iso(seit)).days > 300:
                    con.close(); raise HttpError(400, "Bitte den 1. Tag der letzten Periode angeben")
            else:
                seit = None
            con.execute("UPDATE settings SET schwanger_seit=? WHERE user_id=?", (seit, u["id"]))
            con.commit(); con.close()
            return self.json({"ok": True, "schwanger_seit": seit})

        # ---- Web-Push-Erinnerungen ----
        if (meth, path) == ("GET", "/api/push"):
            try:
                with open(os.path.join(PUSH_DIR, "vapid-public.txt")) as f: key = f.read().strip()
            except OSError: key = None
            con = db()
            einst = push_einst_lesen(con, u["id"])
            abos = [r["endpoint"] for r in con.execute("SELECT endpoint FROM push_abos WHERE user_id=?", (u["id"],))]
            con.close()
            return self.json({"key": key, "einst": einst, "abos": abos})
        if (meth, path) == ("POST", "/api/push/abo"):
            b = self.body()
            ep = str(b.get("endpoint") or ""); keys = b.get("keys") or {}
            host = urlparse(ep).hostname or ""
            if not ep.startswith("https://") or len(ep) > 1000 or \
               not any(host == d or (d.startswith(".") and host.endswith(d)) for d in PUSH_DIENSTE):
                raise HttpError(400, "Unbekannter Push-Dienst")
            p256, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{80,100}", p256) or not re.fullmatch(r"[A-Za-z0-9_-]{16,32}", auth):
                raise HttpError(400, "Push-Schlüssel ungültig")
            con = db()
            con.execute("INSERT INTO push_abos(user_id,endpoint,p256dh,auth,created) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, "
                        "auth=excluded.auth", (u["id"], ep, p256, auth, time.time()))
            con.execute("INSERT OR IGNORE INTO push_einst(user_id) VALUES(?)", (u["id"],))
            con.commit(); con.close()
            return self.json({"ok": True})
        if (meth, path) == ("DELETE", "/api/push/abo"):
            b = self.body()
            con = db(); con.execute("DELETE FROM push_abos WHERE user_id=? AND endpoint=?", (u["id"], str(b.get("endpoint") or "")))
            con.commit(); con.close()
            return self.json({"ok": True})
        if (meth, path) == ("POST", "/api/push/einst"):
            b = self.body()
            con = db()
            alt = push_einst_lesen(con, u["id"])
            werte = {}
            for k, v in PUSH_VORGABE.items():
                if k.startswith("uhr_"):
                    uhr = str(b.get(k) or alt[k])
                    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", uhr): con.close(); raise HttpError(400, "Uhrzeit HH:MM")
                    werte[k] = uhr
                else:
                    werte[k] = 1 if b.get(k) else 0
            con.execute("INSERT OR IGNORE INTO push_einst(user_id) VALUES(?)", (u["id"],))
            con.execute("UPDATE push_einst SET " + ", ".join(f"{k}=?" for k in werte) + " WHERE user_id=?",
                        (*werte.values(), u["id"]))
            con.commit(); con.close()
            return self.json({"ok": True})
        if (meth, path) == ("POST", "/api/push/test"):
            con = db()
            n = con.execute("UPDATE push_abos SET test=1 WHERE user_id=?", (u["id"],)).rowcount
            con.commit(); con.close()
            if not n: raise HttpError(409, "Auf keinem Gerät aktiviert")
            push_wecken()
            return self.json({"ok": True})

        # ---- Export der eigenen Daten / Konto löschen ----
        if (meth, path) == ("GET", "/api/export/json"):
            con = db()
            daten = {"exportiert": time.strftime("%Y-%m-%d %H:%M"), "konto": {k: u[k] for k in ("username", "display_name")},
                     "einstellungen": {k: v for k, v in get_settings(con, u["id"]).items() if k != "user_id"},
                     "perioden": get_cycles(con, u["id"]),
                     "tage": [{k: (json.loads(v or "[]") if k == "symptoms" else v) for k, v in dict(r).items() if k != "user_id"}
                              for r in con.execute("SELECT * FROM day_logs WHERE user_id=? ORDER BY date", (u["id"],))]}
            con.close()
            return self._download(json.dumps(daten, ensure_ascii=False, indent=1).encode(),
                                  "application/json", f"zyklus-{u['username']}-{today.isoformat()}.json")
        if (meth, path) == ("GET", "/api/export/csv"):
            import csv, io
            con = db(); cycles = get_cycles(con, u["id"])
            tage = con.execute("SELECT * FROM day_logs WHERE user_id=? ORDER BY date", (u["id"],)).fetchall()
            con.close()
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(["Art", "Datum", "Ende", "Symptome", "Stimmung", "Energie", "Temperatur", "LH-Test", "Zervixschleim", "Notiz"])
            for c in cycles: w.writerow(["Periode", c["start"], c["end"] or "", "", "", "", "", "", "", ""])
            for r in tage:
                w.writerow(["Tag", r["date"], "", ", ".join(json.loads(r["symptoms"] or "[]")), r["mood"] or "",
                            r["energy"] or "", str(r["temp"]).replace(".", ",") if r["temp"] else "",
                            r["lh"] or "", r["schleim"] or "", r["note"] or ""])
            return self._download(("﻿" + buf.getvalue()).encode(), "text/csv; charset=utf-8",
                                  f"zyklus-{u['username']}-{today.isoformat()}.csv")
        if (meth, path) == ("GET", "/api/export/bericht"):
            return self._send(200, arztbericht(u, today).encode(), "text/html; charset=utf-8")
        if (meth, path) == ("DELETE", "/api/me"):
            b = self.body()
            con = db()
            row = con.execute("SELECT salt, hash, role FROM users WHERE id=?", (u["id"],)).fetchone()
            if not row or not check_pw(str(b.get("passwort") or ""), row["salt"], row["hash"]):
                con.close(); raise HttpError(401, "Passwort falsch")
            if row["role"] == "admin":
                con.close(); raise HttpError(403, "Das Admin-Konto kann sich nicht selbst löschen")
            konto_loeschen(con, u["id"])
            con.commit(); con.close()
            print(f"Benutzer {u['username']} hat das eigene Konto gelöscht", flush=True)
            return self.json({"ok": True}, headers={"Set-Cookie": f"zyklus=; Path={self.cookie_path()}; Max-Age=0; "
                                                     "HttpOnly; SameSite=Lax" + ("; Secure" if self.is_https() else "")})

        # ---- Admin: Zugangseinladungen ----
        if path.startswith("/api/admin/"):
            admin = require_admin(self)
            if (meth, path) == ("POST", "/api/admin/invite"):
                code = secrets.token_hex(4).upper()
                con = db()
                con.execute("INSERT INTO invites(code,created_by,created) VALUES(?,?,?)",
                            (code, admin["id"], time.time()))
                con.commit(); con.close()
                return self.json({"ok": True, "code": code})
            if (meth, path) == ("GET", "/api/admin/anfragen"):
                con = db(); liste = offene_anfragen(con); con.close()
                return self.json({"anfragen": liste})
            if (meth, path) == ("POST", "/api/admin/anfrage"):
                b = self.body()
                con = db()
                a = con.execute("SELECT * FROM anfragen WHERE id=?", (int(b.get("id") or 0),)).fetchone()
                if not a: con.close(); raise HttpError(404, "Anfrage nicht (mehr) da")
                if b.get("annehmen"):
                    try:
                        cur = con.execute("INSERT INTO users(username,display_name,salt,hash,role,created) VALUES(?,?,?,?,?,?)",
                                          (a["username"], a["display_name"], a["salt"], a["hash"], "user", time.time()))
                    except sqlite3.IntegrityError:
                        con.close(); raise HttpError(409, "Username inzwischen vergeben — bitte ablehnen")
                    con.execute("INSERT INTO settings(user_id) VALUES(?)", (cur.lastrowid,))
                con.execute("DELETE FROM anfragen WHERE id=?", (a["id"],))
                con.execute("DELETE FROM push_gesendet WHERE art='anfrage' AND bezug=?", (str(a["id"]),))
                con.commit(); con.close()
                print(f"Admin {admin['username']} hat die Anfrage von {a['username']} "
                      f"{'angenommen' if b.get('annehmen') else 'abgelehnt'}", flush=True)
                return self.json({"ok": True})
            if (meth, path) == ("GET", "/api/admin/invites"):
                con = db()
                rows = con.execute(
                    "SELECT i.code, i.created, i.used_at, u.display_name AS benutzt_von "
                    "FROM invites i LEFT JOIN users u ON u.id=i.used_by "
                    "ORDER BY i.created DESC LIMIT 100").fetchall()
                users = con.execute(
                    "SELECT username, display_name, role FROM users ORDER BY created").fetchall()
                con.close()
                return self.json({"einladungen": [dict(r) for r in rows],
                                  "benutzer": [dict(r) for r in users]})
            if (meth, path) == ("GET", "/api/admin/backup"):
                import tempfile
                tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
                tmp.close()
                src = db(); dst = sqlite3.connect(tmp.name)
                with dst: src.backup(dst)
                src.close(); dst.close()
                with open(tmp.name, "rb") as f: data = f.read()
                os.unlink(tmp.name)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition",
                                 'attachment; filename="zyklus-backup-%s.db"' % time.strftime("%Y-%m-%d-%H%M"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if (meth, path) == ("DELETE", "/api/admin/user"):
                # Konto + ALLE seine Daten löschen (Perioden, Notizen, Einstellungen, Sitzungen, Verknüpfungen).
                # Admins (auch man selbst) sind ausgenommen.
                name = (q.get("username") or [""])[0].strip().lower()
                con = db()
                ziel = con.execute("SELECT id, role FROM users WHERE username=?", (name,)).fetchone()
                if not ziel: con.close(); raise HttpError(404, "Benutzer nicht gefunden")
                if ziel["role"] == "admin" or ziel["id"] == admin["id"]:
                    con.close(); raise HttpError(403, "Admin-Konten können nicht gelöscht werden")
                konto_loeschen(con, ziel["id"])
                con.commit(); con.close()
                print(f"Admin {admin['username']} hat Benutzer {name} gelöscht", flush=True)
                return self.json({"ok": True})
            if (meth, path) == ("DELETE", "/api/admin/invite"):
                code = (q.get("code") or [""])[0].strip().upper()
                con = db()
                cur = con.execute("DELETE FROM invites WHERE code=? AND used_by IS NULL", (code,))
                con.commit(); con.close()
                if cur.rowcount == 0: raise HttpError(404, "Code nicht gefunden (oder schon benutzt)")
                return self.json({"ok": True})

        raise HttpError(404, "unbekannter Endpunkt")

    def _download(self, data, ctype, name):
        self._send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})

    def _login(self, uid, name):
        tok = secrets.token_urlsafe(32)
        con = db()
        con.execute("INSERT INTO sessions(token,user_id,expires) VALUES(?,?,?)",
                    (tok, uid, time.time() + SESSION_TTL))
        con.commit(); con.close()
        ck = f"zyklus={tok}; Path={self.cookie_path()}; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL}" + ("; Secure" if self.is_https() else "")
        return self.json({"ok": True, "user": {"id": uid, "name": name}}, headers={"Set-Cookie": ck})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("ZYKLUS_PORT") or 8765))
    ap.add_argument("--host", default=os.environ.get("ZYKLUS_HOST") or "127.0.0.1")
    ap.add_argument("--passwort", metavar="BENUTZER", help="Passwort für BENUTZER setzen und beenden")
    ap.add_argument("--einmal-link", metavar="BENUTZER", help="einmaligen Passwort-Link für BENUTZER ausgeben")
    ap.add_argument("--minuten", type=int, default=30, help="Gültigkeit des Einmal-Links (Standard 30)")
    args = ap.parse_args()
    init_db()
    info = bootstrap_admin()
    if args.passwort:
        return passwort_setzen(args.passwort)
    if args.einmal_link:
        return einmal_link(args.einmal_link, max(1, min(args.minuten, 24 * 60)))
    if info:
        user, mit_pw = info
        print(f"⚡ Erster Start: Admin-Konto '{user}' angelegt" + (" (Passwort aus ENV)" if mit_pw else ""),
              flush=True)
    offen = admin_ohne_passwort()
    if offen:   # bei jedem Start ein neuer Link, bis ein Admin ein Passwort hat (der alte gilt dann nicht mehr)
        print(f"🔑 Admin '{offen}' hat noch kein Passwort. Link öffnen und Passwort festlegen:", flush=True)
        einmal_link(offen, 24 * 60, args.port)
        print(f"   (oder auf dem Server: python3 server.py --passwort {offen})", flush=True)
    srv = ThreadingHTTPServer((args.host, args.port), H)
    print(f"Zyklus-PWA läuft auf http://{args.host}:{args.port}  (DB: {DB_PATH})", flush=True)
    srv.serve_forever()

if __name__ == "__main__":
    main()

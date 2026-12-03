#!/usr/bin/env python3
"""Zyklus-Erinnerungen per Web-Push.

Läuft als eigener Dienst (zyklus-erinnerung.timer alle 15 min, zyklus-erinnerung.path für Testnachrichten),
weil der Webdienst selbst nicht ins Internet darf. Braucht python3-cryptography.
Schlüssel (VAPID) liegen neben der Datenbank: vapid.pem (privat), vapid-public.txt (liest der Webdienst).

Aufruf: erinnerung.py [--schluessel] [--trocken]
  --schluessel  nur Schlüssel anlegen (falls noch keine da sind)
  --trocken     nichts senden, nur ausgeben, was fällig wäre
"""
import base64, datetime, json, os, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# „sub“ der VAPID-Signatur (Pflicht für die Push-Dienste): mailto:… oder die https-Adresse der App
KONTAKT = os.environ.get("ZYKLUS_KONTAKT") or server.oeffentliche_adresse()

def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def b64u_dec(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
def roh(pub): return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

def schluessel():
    pfad = os.path.join(server.PUSH_DIR, "vapid.pem")
    if os.path.exists(pfad):
        with open(pfad, "rb") as f: priv = serialization.load_pem_private_key(f.read(), None)
    else:
        priv = ec.generate_private_key(ec.SECP256R1())
        fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    oeff = os.path.join(server.PUSH_DIR, "vapid-public.txt")
    if not os.path.exists(oeff):
        with open(oeff, "w") as f: f.write(b64u(roh(priv.public_key())))
    return priv

def verschluesseln(p256dh, auth, nutzlast):
    """RFC 8291 (aes128gcm): Inhalt nur für dieses Gerät lesbar, auch der Push-Dienst sieht nichts."""
    ua_roh = b64u_dec(p256dh)
    ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_roh)
    as_priv = ec.generate_private_key(ec.SECP256R1()); as_roh = roh(as_priv.public_key())
    geteilt = as_priv.exchange(ec.ECDH(), ua)
    ikm = HKDF(hashes.SHA256(), 32, b64u_dec(auth), b"WebPush: info\x00" + ua_roh + as_roh).derive(geteilt)
    salz = os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salz, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salz, b"Content-Encoding: nonce\x00").derive(ikm)
    chiffre = AESGCM(cek).encrypt(nonce, nutzlast + b"\x02", None)
    return salz + (4096).to_bytes(4, "big") + bytes([len(as_roh)]) + as_roh + chiffre

def vapid(endpoint, priv):
    """RFC 8292: signiertes Kurz-Token (ES256), damit der Push-Dienst den Absender kennt."""
    u = urllib.parse.urlparse(endpoint)
    kopf = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    inhalt = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                              "sub": KONTAKT}).encode())
    r, s = decode_dss_signature(priv.sign(f"{kopf}.{inhalt}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={kopf}.{inhalt}.{sig}, k={b64u(roh(priv.public_key()))}"

def senden(abo, priv, titel, text, tag):
    daten = verschluesseln(abo["p256dh"], abo["auth"],
                           json.dumps({"title": titel, "body": text, "tag": tag}, ensure_ascii=False).encode())
    req = urllib.request.Request(abo["endpoint"], data=daten, method="POST", headers={
        "Authorization": vapid(abo["endpoint"], priv), "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "normal"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception as e:
        print("Push nicht erreichbar:", type(e).__name__, e, flush=True); return 0

def kurz(iso): return f"{int(iso[8:10])}.{int(iso[5:7])}." if iso else "—"

def fuer_zyklus(con, oid, name, einst, heute, eigen):
    """Fällige Erinnerungen zu einem Zyklus → [(art, bezug, titel, text)]."""
    s = server.get_settings(con, oid); c = server.get_cycles(con, oid); z = server.get_zeichen(con, oid)
    st = server.compute_status(s, c, heute, z)
    if not st.get("has_data"): return []
    h = heute.isoformat(); vor = "" if eigen else f"{name}: "
    out = []
    if st.get("schwanger"):
        sw = st["schwanger"]
        if einst["periode"] and sw["tage"] == 0 and sw["wochen"] >= 4:
            out.append(("ssw", str(sw["wochen"]), f"{vor}{sw['ssw_nr']}. SSW beginnt", sw["meilenstein"]))
        return out
    doku = st["cycle_ref"] == "dokumentiert"
    if einst["periode"] and doku and st["until_next"] == 2:
        out.append(("periode", st["next_period"], f"{vor}Periode in etwa 2 Tagen",
                    f"Erwartet etwa {kurz(st['next_period_frueh'])}–{kurz(st['next_period_spaet'])}."))
    if einst["fruchtbar"] and doku and st["fertile_start"] == h:
        spitze = f", am fruchtbarsten {kurz(st['hoch_start'])}–{kurz(st['hoch_end'])}" if st["hoch_start"] else ""
        text = f"Fruchtbar möglich bis etwa {kurz(st['fertile_end'])}{spitze}."
        if st["ziel"] == "verhuetung": text += " Nicht ungeschützt!"
        out.append(("fruchtbar", h, f"{vor}Fruchtbare Tage beginnen", text))
    te = st.get("test")
    if einst["test"] and te:
        if te["frueh"] == h and st["ziel"] == "kinderwunsch":
            out.append(("test-frueh", h, f"{vor}Frühtest ab heute möglich",
                        f"Am besten mit Morgenurin. Zuverlässig ab {kurz(te['sicher'])}."))
        if te["sicher"] == h:
            out.append(("test", h, f"{vor}Periode ausgeblieben?", "Ab heute ist ein Schwangerschaftstest zuverlässig."))
    if eigen and einst["messen"] and not (st.get("eisprung_quelle") and (st.get("dpo") or 0) >= 3):
        out.append(("messen", h, "Guten Morgen 🌡️", "Temperatur vor dem Aufstehen messen" +
                    (" · heute LH-Test machen" if st["fertile"] else "") + " — dann in der App notieren."))
    return out

def faellig_ab(art, einst, jetzt):
    """Ist die Uhrzeit dieser Erinnerungsart heute erreicht? (jetzt = "HH:MM")"""
    return jetzt >= einst[server.PUSH_UHR[art]]

def admin_nachrichten(con, uid):
    """Neue Zugangsanfragen für Admins — sofort, nicht erst zur Erinnerungszeit → [(art, bezug, titel, text)]."""
    r = con.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
    if not r or r["role"] != "admin": return []
    return [("anfrage", str(a["id"]), "Neue Zugangsanfrage",
             f"{a['display_name']} (@{a['username']}) möchte ein Konto — im Profil annehmen oder ablehnen.")
            for a in server.offene_anfragen(con)]

def main():
    trocken = "--trocken" in sys.argv
    server.init_db()
    priv = schluessel()
    if "--schluessel" in sys.argv: return print("Schlüssel:", os.path.join(server.PUSH_DIR, "vapid-public.txt"))
    if not KONTAKT.startswith(("mailto:", "https://")):
        print(f"Warnung: Absender {KONTAKT} — Push-Dienste verlangen mailto: oder https:// "
              "(ZYKLUS_PUBLIC_URL oder ZYKLUS_KONTAKT setzen)", flush=True)
    con = server.db()
    heute = datetime.date.today(); jetzt = time.strftime("%H:%M")
    gesendet = 0
    for (uid,) in con.execute("SELECT DISTINCT user_id FROM push_abos").fetchall():
        abos = [dict(r) for r in con.execute("SELECT * FROM push_abos WHERE user_id=?", (uid,))]
        einst = server.push_einst_lesen(con, uid)
        faellig = []    # (fuer_id, art, bezug, titel, text)
        for a in abos:
            if a["test"]:
                faellig.append((None, "test-nachricht", str(a["id"]), "Zyklus 🔔",
                                "Erinnerungen sind aktiv — jede kommt zu ihrer eingestellten Uhrzeit."))
        for art, bezug, titel, text in (admin_nachrichten(con, uid) if einst.get("anfragen", 1) else []):
            if not con.execute("SELECT 1 FROM push_gesendet WHERE user_id=? AND fuer_id=0 AND art=? AND bezug=?",
                               (uid, art, bezug)).fetchone():
                faellig.append((0, art, bezug, titel, text))
        # Erinnerungen zum eigenen und (wenn gewünscht) zu mitgelesenen Zyklen — jede Art ab ihrer Uhrzeit
        ziele = []
        s = server.get_settings(con, uid)
        if s["selbst_eintragen"]: ziele.append((uid, None, True))
        if einst["mitlesen"]:
            ziele += [(v["id"], v["display_name"], False) for v in server.sichtbar_fuer(con, uid)]
        for oid, name, eigen in ziele:
            for art, bezug, titel, text in fuer_zyklus(con, oid, name, einst, heute, eigen):
                if not faellig_ab(art, einst, jetzt): continue
                if not con.execute("SELECT 1 FROM push_gesendet WHERE user_id=? AND fuer_id=? AND art=? AND bezug=?",
                                   (uid, oid, art, bezug)).fetchone():
                    faellig.append((oid, art, bezug, titel, text))
        for oid, art, bezug, titel, text in faellig:
            if einst["diskret"] and art != "test-nachricht": titel, text = "Zyklus", "Neue Erinnerung — öffne die App."
            ziel_abos = [a for a in abos if a["test"]] if art == "test-nachricht" else abos
            if art == "test-nachricht": ziel_abos = [a for a in ziel_abos if str(a["id"]) == bezug]
            if trocken:
                print(f"[trocken] Konto {uid} ← {art}: {titel} — {text}"); continue
            ok = False
            for a in ziel_abos:
                code = senden(a, priv, titel, text, f"zyklus-{art}")
                if code in (200, 201, 202): ok = True
                elif code in (404, 410):    # Abo abgelaufen oder vom Gerät zurückgezogen
                    con.execute("DELETE FROM push_abos WHERE id=?", (a["id"],))
                elif code: print(f"Push an Konto {uid}: HTTP {code}", flush=True)
            if art == "test-nachricht":
                con.execute("UPDATE push_abos SET test=0 WHERE id=?", (int(bezug),))
            elif ok:
                con.execute("INSERT OR IGNORE INTO push_gesendet(user_id,fuer_id,art,bezug,zeit) VALUES(?,?,?,?,?)",
                            (uid, oid, art, bezug, time.time()))
            gesendet += ok
            con.commit()
    con.execute("DELETE FROM push_gesendet WHERE zeit < ?", (time.time() - 400 * 86400,))
    con.commit(); con.close()
    if gesendet: print(f"{gesendet} Erinnerung(en) gesendet", flush=True)

if __name__ == "__main__":
    main()

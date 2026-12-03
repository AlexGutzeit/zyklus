#!/usr/bin/env python3
"""Probe der Web-Push-Verschlüsselung und -Signatur: simuliert das Gerät und entschlüsselt wieder.
Aufruf: python3 test_push.py   (Test-Schlüssel in einem Wegwerf-Ordner, nie neben der echten Datenbank)"""
import atexit, json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_ordner = tempfile.mkdtemp(prefix="zyklus-push-test-")
atexit.register(shutil.rmtree, _ordner, True)
os.environ["ZYKLUS_DB"] = os.path.join(_ordner, "probe.db")   # vor dem Import: legt PUSH_DIR fest
import erinnerung as er
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

FEHLER = []
def check(c, msg):
    print(("ok   " if c else "FAIL ") + msg)
    if not c: FEHLER.append(msg)

# Gerät: eigener Schlüssel + auth-Geheimnis
ua = ec.generate_private_key(ec.SECP256R1()); ua_roh = er.roh(ua.public_key()); auth = os.urandom(16)
nachricht = json.dumps({"title": "Zyklus 🔔", "body": "Ümläute gehen"}, ensure_ascii=False).encode()
body = er.verschluesseln(er.b64u(ua_roh), er.b64u(auth), nachricht)

# RFC 8291 rückwärts
salz, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
as_roh = body[21:21 + idlen]; chiffre = body[21 + idlen:]
check(rs == 4096 and idlen == 65, "Kopf: rs 4096, Absenderschlüssel 65 Byte")
geteilt = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_roh))
ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_roh + as_roh).derive(geteilt)
cek = HKDF(hashes.SHA256(), 16, salz, b"Content-Encoding: aes128gcm\x00").derive(ikm)
nonce = HKDF(hashes.SHA256(), 12, salz, b"Content-Encoding: nonce\x00").derive(ikm)
klar = AESGCM(cek).decrypt(nonce, chiffre, None)
check(klar[-1] == 2 and klar[:-1] == nachricht, "Gerät kann entschlüsseln, Inhalt gleich")

# VAPID-Signatur prüfen
priv = er.schluessel()
kopf = er.vapid("https://fcm.googleapis.com/fcm/send/abc", priv)
t = kopf.split("t=")[1].split(",")[0]; k = kopf.split("k=")[1]
h, i, s = t.split(".")
sig = er.b64u_dec(s)
pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), er.b64u_dec(k))
try:
    pub.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
               f"{h}.{i}".encode(), ec.ECDSA(hashes.SHA256())); gut = True
except Exception: gut = False
check(gut, "VAPID-Signatur gültig")
check(json.loads(er.b64u_dec(i))["aud"] == "https://fcm.googleapis.com", "aud = Ursprung des Push-Dienstes")
with open(os.path.join(er.server.PUSH_DIR, "vapid-public.txt")) as f:
    check(f.read().strip() == k, "öffentlicher Schlüssel für den Webdienst stimmt")
# Welche Erinnerung an welchem Tag?
import datetime
srv = er.server
srv.init_db(); con = srv.db()
con.execute("INSERT INTO users(id,username,display_name,salt,hash,created) VALUES(77,'probe','Probe','','!',0)")
start = datetime.date(2026, 11, 1)
for i in range(4):
    s = start - datetime.timedelta(days=28 * (3 - i))
    con.execute("INSERT INTO cycles(user_id,start,end) VALUES(77,?,?)", (s.isoformat(), (s + datetime.timedelta(days=4)).isoformat()))
con.commit()
einst = {"periode": 1, "fruchtbar": 1, "test": 1, "messen": 1}
def arten(tag, eigen=True):
    return [a for a, *_ in er.fuer_zyklus(con, 77, "Probe", einst, start + datetime.timedelta(days=tag - 1), eigen)]
st = srv.compute_status(srv.get_settings(con, 77), srv.get_cycles(con, 77), start)
fs = (datetime.date.fromisoformat(st["fertile_start"]) - start).days + 1
check("fruchtbar" in arten(fs) and "fruchtbar" not in arten(fs + 1), f"„Fruchtbare Tage beginnen“ genau an Zyklustag {fs}")
check("periode" in arten(27) and "periode" not in arten(26), "„Periode in 2 Tagen“ an Tag 27 (Periode Tag 29)")
st = srv.compute_status(srv.get_settings(con, 77), srv.get_cycles(con, 77), start + datetime.timedelta(days=20))
sicher = (datetime.date.fromisoformat(st["test"]["sicher"]) - start).days + 1
check("test" in arten(sicher), f"„Test zuverlässig“ an Tag {sicher}")
check("messen" in arten(3) and "messen" not in arten(3, eigen=False), "Messen nur für den eigenen Zyklus")
check(all(t.startswith("Probe: ") for _, _, t, _ in er.fuer_zyklus(con, 77, "Probe", einst, start + datetime.timedelta(days=26), False)),
      "mitgelesene Zyklen mit Namen davor")
con.execute("UPDATE settings SET schwanger_seit='2026-11-01' WHERE user_id=77"); con.commit()
check(arten(29) == ["ssw"] and arten(30) == [], "schwanger: nur Nachricht zur neuen SSW")
# Neue Zugangsanfrage → Nachricht nur an Admins
import time as _t
con.execute("INSERT INTO users(id,username,display_name,salt,hash,role,created) VALUES(78,'chef','Chef','','!','admin',0)")
con.execute("INSERT INTO anfragen(username,display_name,salt,hash,nachricht,created) VALUES('neu','Neue','','',NULL,?)", (_t.time(),))
con.commit()
check([a for a, *_ in er.admin_nachrichten(con, 78)] == ["anfrage"], "Admin bekommt Nachricht zur Anfrage")
check(er.admin_nachrichten(con, 77) == [], "Nicht-Admin bekommt nichts")
# Eigene Uhrzeit je Erinnerung
e = srv.push_einst_lesen(con, 77)
check(e["uhr_messen"] == "06:30" and e["uhr_periode"] == "08:00", "Vorgaben: Messen 06:30, Rest 08:00")
check(er.faellig_ab("messen", e, "06:30") and not er.faellig_ab("periode", e, "07:59"), "Messen ab 06:30, Periode erst ab 08:00")
check(er.faellig_ab("ssw", e, "08:00") and not er.faellig_ab("test-frueh", e, "07:00"), "SSW wie Periode, Frühtest wie Test")
# Migration: alte gemeinsame Uhrzeit wird übernommen
import sqlite3, tempfile
alt = tempfile.mktemp(suffix=".db")
c2 = sqlite3.connect(alt)
c2.executescript("""CREATE TABLE push_einst(user_id INTEGER PRIMARY KEY, uhrzeit TEXT DEFAULT '08:00', periode INTEGER DEFAULT 1,
  fruchtbar INTEGER DEFAULT 1, test INTEGER DEFAULT 1, messen INTEGER DEFAULT 0, mitlesen INTEGER DEFAULT 0, diskret INTEGER DEFAULT 0);
  INSERT INTO push_einst(user_id, uhrzeit) VALUES(5, '18:00');"""); c2.commit(); c2.close()
alt_db = srv.DB_PATH; srv.DB_PATH = alt
try:
    srv.init_db(); c3 = srv.db(); e = srv.push_einst_lesen(c3, 5); c3.close()
finally:
    srv.DB_PATH = alt_db; os.unlink(alt)
check(e["uhr_periode"] == e["uhr_fruchtbar"] == e["uhr_test"] == "18:00" and e["uhr_messen"] == "06:30",
      f"Migration: 18:00 übernommen, Messen 06:30 ({e['uhr_periode']}, {e['uhr_messen']})")
print(f"\n{len(FEHLER)} Fehler"); sys.exit(1 if FEHLER else 0)

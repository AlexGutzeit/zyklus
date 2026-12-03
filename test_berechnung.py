#!/usr/bin/env python3
"""Probe der Zyklusberechnung (ohne Server): python3 test_berechnung.py"""
import datetime, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server import compute_status, month_grid, fruchtbarkeit, zyklus_modell

FEHLER = []
def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: FEHLER.append(msg)

T = datetime.timedelta(days=1)
S = {"avg_cycle": 28, "period_len": 5, "luteal": 14}
D = lambda s: datetime.date.fromisoformat(s)

def zyklen(start, laengen, dauer=5):
    out, d = [], D(start)
    for l in laengen + [None]:
        out.append({"start": d.isoformat(), "end": (d + (dauer - 1) * T).isoformat()})
        if l: d += l * T
    return out

# 1) Fruchtbarkeits-Stufen: regelmäßig → wenige Spitzentage um den Eisprung, breiteres „möglich“
st = fruchtbarkeit(14, 1.41)
hoch = sorted(t for t, s in st.items() if s == 2); moegl = sorted(st)
print("  σ=1.41 hoch", hoch, "möglich", moegl[0], "–", moegl[-1])
check(hoch and hoch[0] >= 10 and hoch[-1] <= 15 and 3 <= len(hoch) <= 4, "regelmäßig: 3–4 Spitzentage um Tag 14")
check(moegl[0] <= 9 and moegl[-1] >= 15, "regelmäßig: möglich-Fenster reicht vor und nach die Spitze")
st = fruchtbarkeit(14, 5)
check(not any(s == 2 for s in st.values()), "sehr unregelmäßig (σ=5): keine Spitzentage behauptet")
check(len(st) > len(moegl), "sehr unregelmäßig: breiteres Fenster")

# 2) Modell: Länge, Streuung, Ausreißer, gelernte Blutungsdauer
c = zyklen("2026-05-01", [28, 29, 27, 56, 28, 28], dauer=4)
m = zyklus_modell(S, c)
check(m["avg"] == 28 and m["ausreisser"] == 1, f"Ausreißer 56 (vergessene Periode) verworfen: Ø {m['avg']}, {m['ausreisser']} Ausreißer")
check(m["period_len"] == 4 and m["period_len_gelernt"], "Blutungsdauer aus Einträgen gelernt (4)")
check(zyklus_modell(S, [])["sigma_l"] == 2.0, "ohne Daten: Vorgabe-Streuung 2 Tage")

# 3) Heute im offenen Zyklus (regelmäßig 28)
c = zyklen("2026-07-01", [28] * 5)
start = D(c[-1]["start"])
s = compute_status(S, c, start + 12 * T)            # Zyklustag 13
check(s["cycle_day"] == 13 and s["fruchtbarkeit"] == 2, f"Tag 13 sehr fruchtbar (Stufe {s['fruchtbarkeit']})")
check(s["ovulation_date"] == (start + 13 * T).isoformat(), "Eisprung Tag 14")
check(s["fertile_start"] < s["hoch_start"] <= s["hoch_end"] <= s["fertile_end"], "Fenster: möglich umschließt sehr fruchtbar")
check(s["next_period_frueh"] < s["next_period"] < s["next_period_spaet"], "nächste Periode als Spanne")
check(s["test"] is None, "vor dem Eisprung kein Test-Hinweis")
s = compute_status(S, c, start + 3 * T)
check(s["fruchtbarkeit"] == 0 and s["phase"] == "menstrual", "Tag 4: Periode, nicht fruchtbar")
s = compute_status(S, c, start + 20 * T)            # Tag 21
check(s["test"] and s["test"]["stand"] == "spaeter", "Tag 21: Test erst später")
fr, si = D(s["test"]["frueh"]), D(s["test"]["sicher"])
check((fr - start).days + 1 in (25, 26), f"Frühtest ab Zyklustag {(fr - start).days + 1}")
check(si >= start + 28 * T, f"zuverlässiger Test ab {si} (nicht vor erwarteter Periode)")
s = compute_status(S, c, fr)
check(s["test"]["stand"] == "frueh", "am Frühtest-Tag: Stand frueh")
s = compute_status(S, c, si + 3 * T)
check(s["test"]["stand"] == "sicher" and s["real_period_over"], "Periode überfällig → Test zuverlässig")

# 4) Abgeschlossener Zyklus rückwärts vom echten nächsten Beginn
c = zyklen("2026-07-01", [32, 28])                   # erster Zyklus 32 Tage
s = compute_status(S, c, D("2026-07-10"))
check(s["abgeschlossen"] and s["ovulation_date"] == "2026-07-18", f"32er Zyklus: Eisprung Tag 18 ({s['ovulation_date']})")
check(s["eisprung_unsicher"] == 1 and s["test"] is None, "abgeschlossen: ±1, kein Test-Hinweis")

# 5) Kalender: Stufen, Test-Markierung, laufende Periode
c = [{"start": "2026-11-01", "end": None}]
g = month_grid(2026, 11, S, c, D("2026-11-03"))
check([x["period"] for x in g[:4]] == [True, True, True, False], "laufende Periode bis heute als echt markiert")
check(any(x["fruchtbarkeit"] == 2 for x in g) and any(x["fruchtbarkeit"] == 1 for x in g), "Kalender: beide Stufen")
g = month_grid(2026, 11, S, c, D("2026-11-20"))
g12 = month_grid(2026, 12, S, c, D("2026-11-20"))   # ohne Vorgeschichte ±2 Tage → zuverlässig erst 01.12.
check(any(x["test"] == "frueh" for x in g) and [x["test"] for x in g12][0] == "sicher", "Kalender: Test-Tage markiert")
check(sum(x["ovulation"] for x in g) == 1, "Kalender: genau ein Eisprung im Monat")
s = compute_status(S, [{"start": "2026-11-01", "end": None}], D("2026-11-15"))
check(any("noch kein Ende" in h for h in s["hinweise"]), "Hinweis: Periodenende fehlt")

# 6) Fruchtbarkeitszeichen: LH-Test und Temperatur bestätigen den Eisprung
from server import eisprung_aus_zeichen, schwanger_status
c = zyklen("2026-09-01", [28, 28, 28]); start = D(c[-1]["start"])      # aktueller Zyklus ab 24.10.
tag = lambda n: (start + (n - 1) * T).isoformat()
z = {tag(17): {"lh": "positiv"}}                                         # später Eisprung: Tag 18
s = compute_status(S, c, start + 18 * T, z)
check(s["ovulation_day"] == 18 and s["eisprung_quelle"] == "LH-Test", f"LH positiv Tag 17 → Eisprung Tag 18 ({s['ovulation_day']})")
check(s["zyklus_laenge"] == 32 and s["eisprung_unsicher"] == 1, f"nächste Periode Eisprung + 14 → Länge {s['zyklus_laenge']}")
check(s["cycle_ref"] == "dokumentiert", "Tag 19 gilt nicht als überfällig/prognostiziert")
z = {tag(t): {"temp": v} for t, v in zip(range(8, 20), [36.4, 36.45, 36.35, 36.4, 36.5, 36.4, 36.45, 36.7, 36.75, 36.8, 36.75, 36.8])}
e = eisprung_aus_zeichen(z, start, start + 25 * T)
check(e and e[0] == start + 13 * T and e[2] == "Temperatur", f"3 über 6 ab Tag 15 → Eisprung Tag 14 ({e and e[0]})")
z2 = dict(z); z2[tag(17)] = {"temp": 36.6}                               # dritte höhere nicht 0,2 darüber → erst später
e2 = eisprung_aus_zeichen(z2, start, start + 25 * T)
check(not e2 or e2[0] != start + 13 * T, "ohne 0,2 °C Abstand keine Bestätigung an der Stelle")
z = {tag(9): {"schleim": "spinnbar"}}
s = compute_status(S, c, start + 8 * T, z)
check(s["fruchtbarkeit"] == 2, "spinnbarer Schleim → sehr fruchtbar")

# 7) Gelbkörperphase aus bestätigten Zyklen lernen
c = zyklen("2026-06-01", [30, 30, 30])
z = {}
for i in range(3):   # LH jeweils Zyklustag 18 → Eisprung 19 → Lutealphase 30 − 18 = 12
    z[(D(c[i]["start"]) + 17 * T).isoformat()] = {"lh": "positiv"}
m = zyklus_modell(S, c, z)
check(m["luteal"] == 12 and m["luteal_gemessen"] == 3, f"Lutealphase gelernt: {m['luteal']} aus {m['luteal_gemessen']}")

# 8) Schwangerschaft
S2 = dict(S, schwanger_seit="2026-10-01")
s = compute_status(S2, zyklen("2026-08-04", [28, 30]), D("2026-11-24"))
sw = s["schwanger"]
check(sw["ssw"] == "7+5" and sw["ssw_nr"] == 8, f"SSW am 24.11.: {sw['ssw']}")
check(sw["et"] == "2027-07-09", f"Geburtstermin Naegele (Zyklus 29 → +1): {sw['et']}")
check(sw["mutterschutz"] == "2027-05-28" and sw["trimester"] == 1, "Mutterschutz 6 Wochen vorher, 1. Trimester")
g = month_grid(2026, 11, S2, zyklen("2026-08-04", [28, 30]), D("2026-11-24"))
check(all(x.get("schwanger") for x in g) and not any(x["fruchtbarkeit"] for x in g), "Kalender: SSW statt Vorhersagen")

print(f"\n{len(FEHLER)} Fehler")
sys.exit(1 if FEHLER else 0)

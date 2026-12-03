# Zyklus

Ein selbst gehosteter **Perioden- und Zyklus-Tracker** für die eigene Familie, für Freundinnen oder für
dich allein. Die Daten liegen auf **deinem** Server in einer einzigen SQLite-Datei. Die App braucht
keine Cloud, kein Werbe-Tracking und kein Konto bei einem Anbieter.

- **Nur Python 3**: Der Server nutzt ausschließlich die Standardbibliothek. Es gibt kein `pip install`
  und keinen Build-Schritt. Nur die optionalen Push-Erinnerungen brauchen das Paket `cryptography`.
- **PWA**: Die App lässt sich auf dem Handy wie eine App auf den Startbildschirm legen und zeigt ohne Netz
  den zuletzt geladenen Stand.
- **Mehrere Konten**: Jedes Konto hat seinen eigenen Zyklus. Einzelne Zyklen lassen sich **zum Mitlesen
  freigeben**, z. B. an den Partner oder die Partnerin, und jederzeit wieder zurücknehmen.
- **Die Vorhersage lernt aus den echten Einträgen**: Zykluslänge, Streuung und Blutungsdauer berechnet sie selbst.
  Mit Temperatur, LH-Test und Zervixschleim wird der Eisprung bestätigt.
- **Jede Instanz beginnt leer**: Beim ersten Start legt die App ihre Datenbank selbst an. Im Repo stehen
  keine Daten.

> ⚠️ **Kein Verhütungsmittel, kein Medizinprodukt.** Fruchtbare Tage und Eisprung sind **Schätzungen**
> aus den eigenen Einträgen. Der Eisprung kann sich in jedem Zyklus verschieben. Verlass dich zur
> Verhütung nicht auf diese App. Bei Kinderwunsch, Beschwerden oder Unregelmäßigkeiten frag
> eine Ärztin oder einen Arzt.

> Lizenz: [MIT](LICENSE). Du darfst die App frei nutzen, anpassen und für andere betreiben, ohne jede
> Gewähr (siehe Lizenztext).

---

## Inhalt

- [Funktionsumfang](#funktionsumfang)
- [Datenschutz: was die App tut und was nicht](#datenschutz-was-die-app-tut-und-was-nicht)
- [Schnellstart (lokal ausprobieren)](#schnellstart-lokal-ausprobieren)
- [Erster Start & Login](#erster-start--login)
- [Erste Schritte nach dem Login](#erste-schritte-nach-dem-login)
- [Konfiguration (Umgebungsvariablen)](#konfiguration-umgebungsvariablen)
- [Produktivbetrieb (Server, HTTPS, Autostart)](#produktivbetrieb-server-https-autostart)
- [Push-Erinnerungen einrichten](#push-erinnerungen-einrichten)
- [Sicherung & Wiederherstellung](#sicherung--wiederherstellung)
- [Update auf eine neue Version](#update-auf-eine-neue-version)
- [Kommandozeile](#kommandozeile)
- [Wie die Vorhersage rechnet](#wie-die-vorhersage-rechnet)
- [Entwicklung & Tests](#entwicklung--tests)
- [Fehlerbehebung (FAQ)](#fehlerbehebung-faq)

---

## Funktionsumfang

Unten gibt es vier Reiter: **🏠 Heute**, **📅 Kalender**, **📈 Analyse** und **👤 Profil**. Wer fremde Zyklen
mitliest, schaltet oben zwischen „Ich“ und den freigegebenen Personen um.

### 🏠 Heute

- Aktuelle **Phase** (Menstruation, Follikelphase, Eisprung, Lutealphase) mit Zyklustag und einem Ring als
  Zykluskarte.
- **Nächste Periode** mit Spanne („etwa 3.–6.“), **fruchtbare Tage** in zwei Stufen (*möglich* /
  *sehr fruchtbar*) und Hinweise, was in der Phase gerade passiert: Hormone, Energie, Sport.
- **Schwangerschaftstest**: Die Karte zeigt, ab wann ein Test sinnvoll und ab wann er zuverlässig ist. Mit dem Ziel
  „Kinderwunsch“ nennt sie auch den frühesten Frühtest.
- **Schwangerschaftsmodus** mit SSW, errechnetem Termin und Meilensteinen statt der Zyklusvorhersage.

### 📅 Kalender

- Monatsansicht mit Periode, Prognose, fruchtbaren Tagen, Eisprung und Testtag. Ein Tipp auf einen Tag
  erklärt ihn unter dem Kalender.
- **Tag notieren**: Blutung, Symptome, Stimmung, Energie, eine Notiz und die Fruchtbarkeitszeichen
  **Basaltemperatur**, **LH-Test** und **Zervixschleim**.

### 📈 Analyse

- Zykluslängen der letzten Zyklen als Balken, Durchschnitt und Streuung, häufigste Symptome.
- **Temperaturkurve** mit erkanntem Temperaturanstieg.

### 👤 Profil

- **Freigaben**: Du erzeugst einen Freigabe-Link. Er gilt 7 Tage und nur einmal. Wer ihn öffnet, liest deinen
  Zyklus **nur lesend** mit, ohne deine Notizen und Symptome. Zurücknehmen geht jederzeit und wirkt
  sofort. Freigaben funktionieren in beide Richtungen und mit beliebig vielen Personen. Konten ohne
  eigenen Zyklus („nur mitlesen“) sind möglich.
- **Ziel**: *beobachten*, *Kinderwunsch* oder *verhüten*. Das Ziel ändert Hinweise und Erinnerungen, nicht die Rechnung.
- **Meine Zyklusdaten**: Zykluslänge, Periodendauer und Gelbkörperphase kannst du von Hand vorgeben. Das ist
  nur für den Anfang nötig, danach rechnet die App aus den Einträgen.
- **Perioden-Historie**: Frühere Perioden lassen sich nachtragen. Je mehr Zyklen eingetragen sind, desto genauer wird die Vorhersage.
- **Erinnerungen (Web-Push)**: Periode in 2 Tagen, fruchtbare Tage beginnen, Test sinnvoll, morgens
  messen. Jede Erinnerung hat ihre eigene Uhrzeit und lässt sich *diskret* stellen, dann steht auf dem
  Sperrbildschirm kein Inhalt.
- **Meine Daten**: **Arztbericht** zum Drucken oder als PDF, **CSV**, **JSON** (alles Eigene) und
  **Konto löschen** mit allen Einträgen.
- **Passwort ändern**: Danach sind alle anderen Geräte abgemeldet.
- **Verwaltung** *(nur Admin)*:
  - Einladungslinks erzeugen (einmalig, 30 Tage gültig)
  - **Zugangsanfragen** annehmen oder ablehnen (die Anmeldeseite hat dafür „Zugang anfragen“)
  - Benutzer löschen
  - **Datenbank-Sicherung** herunterladen

---

## Datenschutz: was die App tut und was nicht

- **Alles bleibt auf deinem Server.** Die App lädt nichts von fremden Servern: keine Schriften, keine
  Skripte, kein CDN, keine Statistik. Eine strenge Content-Security-Policy erzwingt das im Browser.
- **Passwörter** speichert die App nur als PBKDF2-Hash mit 240 000 Runden und Salz. Einladungs-, Freigabe- und
  Passwort-Links liegen nur als SHA-256 in der Datenbank.
- **Push-Nachrichten** gehen über den Push-Dienst des jeweiligen Browsers (Google, Mozilla oder Apple), sind aber
  Ende-zu-Ende verschlüsselt (RFC 8291). Der Dienst sieht nur, *dass* eine Nachricht kommt. Mit „diskret“
  steht auch auf dem Sperrbildschirm nur „Neue Erinnerung“.
- **Wer den Server betreibt, kann technisch alles lesen.** Die Datenbank ist nicht verschlüsselt, und der
  Admin kann sie als Sicherung herunterladen. Betreibe die App also für Menschen, die dir vertrauen, oder
  nur für dich. Das sind **Gesundheitsdaten** (Art. 9 DSGVO): Wer die App für andere anbietet, trägt
  dafür die Verantwortung.
- Mitlesende sehen **nur** Periode, Prognose und Phase, keine Notizen, Symptome oder Temperaturen.

---

## Schnellstart (lokal ausprobieren)

### Voraussetzungen

- **Python 3**. Getestet ist die App mit 3.13 (Debian 13) und 3.14. Ältere Versionen ab 3.9 sollten
  gehen, sind aber nicht geprüft. Prüfen mit:
  ```bash
  python3 --version
  ```
- **git** zum Klonen. Alternativ das Repo als ZIP herunterladen und entpacken.
- Eine eigene Datenbank, einen Webserver und `pip` braucht die App nicht.

### Starten

```bash
git clone https://github.com/AlexGutzeit/zyklus.git
cd zyklus
python3 server.py
```

Im Terminal erscheint:

```
⚡ Erster Start: Admin-Konto 'admin' angelegt
🔑 Admin 'admin' hat noch kein Passwort. Link öffnen und Passwort festlegen:
Einmal-Link für admin (gültig 1440 min, einmal):
http://localhost:8765/?passwort=Kx3…
   (oder auf dem Server: python3 server.py --passwort admin)
Zyklus-PWA läuft auf http://127.0.0.1:8765  (DB: /…/zyklus/perioden.db)
```

Öffne den **Link** im Browser und lege das Admin-Passwort fest (mindestens 8 Zeichen). Danach bist du
angemeldet. Die Datenbank `perioden.db` liegt im Programmordner, solange du `ZYKLUS_DB` nicht setzt.

> **Vom Handy im selben WLAN ausprobieren?** Starte mit `python3 server.py --host 0.0.0.0` und öffne
> `http://<IP-des-Rechners>:8765`. Ohne HTTPS gibt es dort allerdings **keine Push-Erinnerungen** und
> keine Installation als App, und die Daten gehen unverschlüsselt durchs WLAN. Für den echten Betrieb
> gehört ein HTTPS-Proxy davor (siehe [Produktivbetrieb](#produktivbetrieb-server-https-autostart)).

---

## Erster Start & Login

Beim allerersten Start, also bei leerer oder fehlender Datenbank, passiert automatisch Folgendes:

1. Die Datenbank wird angelegt (Standard `perioden.db` neben `server.py`, sonst `ZYKLUS_DB`).
2. Ein Konto **`admin`** mit der Rolle Admin entsteht (Name über `ZYKLUS_ADMIN_USER` änderbar).
3. Das Konto hat **noch kein Passwort**. Der Server schreibt deshalb einen **Einmal-Link** ins Protokoll.
   Der Link gilt 24 Stunden und nur einmal. Solange kein Admin ein Passwort hat, gibt es bei **jedem Neustart einen neuen
   Link**, und der alte wird ungültig. Ins Protokoll kommt nie ein Passwort.

Den Link findest du:

- im Terminal, wenn du `python3 server.py` direkt startest,
- unter systemd mit `journalctl -u zyklus -n 20`.

Steht im Link `localhost`, obwohl die App unter einer echten Adresse läuft, setze
`ZYKLUS_PUBLIC_URL`. Oder ersetze den vorderen Teil des Links von Hand. Wichtig ist nur der Teil ab `?passwort=`.

**Alternativen:**

- Auf dem Server direkt ein Passwort setzen (die Eingabe ist verdeckt):
  ```bash
  python3 server.py --passwort admin
  ```
- Für automatische Installationen: `ZYKLUS_ADMIN_PASS=…` beim **allerersten** Start setzen. Danach wird die Variable nicht mehr
  gelesen; nimm sie dann wieder heraus.

---

## Erste Schritte nach dem Login

1. **Eigenen Zyklus anlegen**, falls du selbst trackst: Als Admin landest du direkt auf *Heute*. Tipp dort auf
   „Periode gestartet“ oder trag unter *Profil → Perioden-Historie* die letzten 2–3 Perioden nach, dann stimmt die
   Vorhersage sofort besser. Wer nur verwaltet, setzt unter *Profil → Freigaben* den Haken
   „Ich habe keinen eigenen Zyklus“. Neue Konten fragt die App bei der ersten Anmeldung selbst nach der letzten
   Periode.
2. **Leute einladen**: *Profil → Verwaltung → Einladungslink erzeugen* und den Link schicken. Damit
   legt die Person ihr eigenes Konto an. Alternativ stellt sie auf der Anmeldeseite eine **Zugangsanfrage**,
   die du annimmst.
3. **Freigeben**: Wer seinen Zyklus teilen möchte, erzeugt unter *Profil → Freigaben* einen Link und
   schickt ihn an die Person, die mitlesen soll. Die Person braucht ein eigenes Konto.
4. **Auf den Startbildschirm legen**: Auf dem Handy im Browsermenü „Zum Startbildschirm hinzufügen“ bzw.
   „App installieren“ wählen.
5. **Erinnerungen** einschalten (*Profil → Erinnerungen*), sobald der
   [Erinnerungsdienst](#push-erinnerungen-einrichten) läuft.

---

## Konfiguration (Umgebungsvariablen)

| Variable | Standard | Bedeutung |
|---|---|---|
| `ZYKLUS_DB` | `perioden.db` neben `server.py` | Pfad der Datenbank. Push-Schlüssel und der Auslöser `push-jetzt` liegen im selben Ordner. |
| `ZYKLUS_HOST` | `127.0.0.1` | Adresse, auf der der Server lauscht (`--host` überschreibt sie). |
| `ZYKLUS_PORT` | `8765` | Port (`--port` überschreibt ihn). |
| `ZYKLUS_PUBLIC_URL` | `http://localhost:<Port>/` | Öffentliche Adresse der App mit `/` am Ende. Sie steckt in den Einmal-Links und dient als Absender der Push-Nachrichten. |
| `ZYKLUS_PROXY` | *(leer)* | IP-Adresse des eigenen Reverse-Proxys, z. B. `127.0.0.1`. **Nur** von dieser Adresse glaubt die App `X-Forwarded-For`, `X-Forwarded-Proto` und `X-Forwarded-Prefix`. Hinter einem Proxy **unbedingt setzen**, sonst teilen sich alle Besucher eine Login-Bremse und das Cookie bekommt kein `Secure`. |
| `ZYKLUS_ADMIN_USER` | `admin` | Name des Admin-Kontos beim ersten Start. |
| `ZYKLUS_ADMIN_PASS` | *(leer)* | Nur für den ersten Start: Admin-Passwort direkt setzen statt per Einmal-Link. |
| `ZYKLUS_KONTAKT` | `ZYKLUS_PUBLIC_URL` | Absender der Push-Signatur (VAPID `sub`), `mailto:du@example.org` oder eine `https://`-Adresse. |
| `TZ` | Systemzeit | Zeitzone, z. B. `Europe/Berlin`. „Heute“ und die Erinnerungszeiten richten sich danach. |

Fest eingebaut sind:

- Sitzungen bleiben 30 Tage gültig.
- Nach 8 Fehlversuchen in 5 Minuten ist die Anmeldung für diese IP gesperrt.
- Je IP sind höchstens 3 Zugangsanfragen pro Stunde möglich, insgesamt höchstens 20 offene.
- Anfragen dürfen höchstens 64 KB groß sein.

---

## Produktivbetrieb (Server, HTTPS, Autostart)

Die folgenden Schritte gelten für einen Linux-Server mit systemd, z. B. Debian oder Ubuntu. Davor läuft
[Caddy](https://caddyserver.com) als HTTPS-Proxy und holt das Zertifikat selbst. Alle Vorlagen liegen in
[`beispiele/`](beispiele/).

```bash
# 1) Code nach /opt/zyklus (gehört root, der Dienst darf ihn nur lesen)
sudo git clone https://github.com/AlexGutzeit/zyklus.git /opt/zyklus

# 2) Eigener Systembenutzer ohne Anmeldung
sudo useradd --system --no-create-home --shell /usr/sbin/nologin zyklus

# 3) Dienst einrichten: Vorlage kopieren und ZYKLUS_PUBLIC_URL auf deine Adresse ändern
sudo cp /opt/zyklus/beispiele/zyklus.service /etc/systemd/system/
sudo nano /etc/systemd/system/zyklus.service
sudo systemctl daemon-reload
sudo systemctl enable --now zyklus

# 4) Einmal-Link fürs Admin-Passwort aus dem Protokoll holen
journalctl -u zyklus -n 20
```

Die Datenbank liegt danach in `/var/lib/zyklus/perioden.db`. Den Ordner darf nur der Dienst lesen
(`StateDirectoryMode=0700`). Die Vorlage härtet den Dienst zusätzlich:

- Er darf außer seiner Datenbank nichts schreiben.
- Er spricht **nur mit localhost**, also mit dem Proxy.
- Er darf nicht ins Internet.

**HTTPS mit Caddy:**

1. Lege einen DNS-Eintrag (A und/oder AAAA) für z. B. `zyklus.example.org` an, der auf den Server zeigt.
2. Übernimm den Block aus [`beispiele/Caddyfile`](beispiele/Caddyfile) in deine Caddy-Konfiguration und ersetze den Namen.
3. `sudo systemctl reload caddy`. Caddy holt das Zertifikat automatisch. Port 80 und 443 müssen von außen erreichbar sein.

Eine **eigene (Sub-)Domain** ist besser als ein Unterpfad: Nur so lässt sich die App zuverlässig als
eigene PWA installieren. Für den Unterpfad gibt es Variante B in der Vorlage.

**Ein anderer Proxy** (nginx, Apache, Traefik) geht genauso. Er muss `X-Forwarded-For` und
`X-Forwarded-Proto` setzen, beim Unterpfad zusätzlich `X-Forwarded-Prefix`. Und `ZYKLUS_PROXY` muss die
Adresse sein, von der der Proxy die App anspricht.

**Kontrolle:**

```bash
systemctl status zyklus
curl -sI https://zyklus.example.org/ | head -1      # HTTP/2 200
```

---

## Push-Erinnerungen einrichten

Die Erinnerungen verschickt ein **eigener kleiner Dienst** (`erinnerung.py`). Er läuft alle 15 Minuten
und sofort, wenn jemand auf „Testnachricht schicken“ tippt. Er ist getrennt vom Webdienst, weil der
Webdienst absichtlich nicht ins Internet darf. Push funktioniert nur über **HTTPS**.

```bash
# 1) Kryptobibliothek (Debian/Ubuntu; sonst: pip install cryptography)
sudo apt install python3-cryptography

# 2) Units kopieren; in zyklus-erinnerung.service ZYKLUS_PUBLIC_URL anpassen
sudo cp /opt/zyklus/beispiele/zyklus-erinnerung.{service,timer,path} /etc/systemd/system/
sudo nano /etc/systemd/system/zyklus-erinnerung.service
sudo systemctl daemon-reload

# 3) Schlüsselpaar (VAPID) einmalig als Benutzer zyklus anlegen
sudo runuser -u zyklus -- env ZYKLUS_DB=/var/lib/zyklus/perioden.db \
     python3 -I /opt/zyklus/erinnerung.py --schluessel

# 4) Einschalten
sudo systemctl enable --now zyklus-erinnerung.timer zyklus-erinnerung.path
```

Danach in der App *Profil → Erinnerungen → Auf diesem Gerät aktivieren* und *Testnachricht schicken*
tippen. Die Nachricht sollte innerhalb weniger Sekunden ankommen.

- Der Schlüssel `vapid.pem` liegt neben der Datenbank. Geht er verloren, müssen alle Geräte die
  Erinnerungen neu aktivieren.
- Auf dem **iPhone** gehen Push-Nachrichten nur, wenn die App über „Zum Home-Bildschirm“ installiert
  ist (ab iOS 16.4).
- Was fällig wäre, ohne etwas zu senden:
  `sudo runuser -u zyklus -- env ZYKLUS_DB=/var/lib/zyklus/perioden.db ZYKLUS_PUBLIC_URL=https://zyklus.example.org/ python3 -I /opt/zyklus/erinnerung.py --trocken`

---

## Sicherung & Wiederherstellung

**Automatisch (empfohlen):** Die Vorlage sichert täglich um 03:20 nach `/var/backups/zyklus/` und hebt
14 Tage auf. Die Sicherung ist nur für root lesbar und läuft über die SQLite-Backup-Schnittstelle, also
auch bei laufendem Dienst sauber.

```bash
sudo install -m 755 /opt/zyklus/beispiele/zyklus-sicherung /usr/local/sbin/zyklus-sicherung
sudo cp /opt/zyklus/beispiele/zyklus-sicherung.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now zyklus-sicherung.timer
sudo systemctl start zyklus-sicherung.service && ls -l /var/backups/zyklus/
```

**Von Hand:** Als Admin unter *Profil → Verwaltung → Datenbank-Backup ziehen*. Die Datei enthält
die Daten **aller** Konten, also sorgsam aufbewahren.

Bewahre zusätzlich `vapid.pem` aus `/var/lib/zyklus/` auf, wenn Push genutzt wird. Eine Kopie
außer Haus (anderer Rechner, verschlüsselt) schützt vor Plattenschaden.

**Wiederherstellen:**

```bash
sudo systemctl stop zyklus
sudo cp /var/backups/zyklus/perioden-JJJJ-MM-TT.db /var/lib/zyklus/perioden.db
sudo chown zyklus:zyklus /var/lib/zyklus/perioden.db && sudo chmod 600 /var/lib/zyklus/perioden.db
sudo systemctl start zyklus
```

---

## Update auf eine neue Version

```bash
sudo systemctl start zyklus-sicherung.service     # vorher sichern
cd /opt/zyklus && sudo git pull
sudo systemctl restart zyklus
```

Neue Spalten und Tabellen legt der Server beim Start selbst an. Vorhandene Daten bleiben erhalten. Die
Geräte holen die neue Oberfläche beim nächsten Öffnen, weil der Service Worker immer zuerst im Netz nachsieht.

---

## Kommandozeile

Unter systemd immer als Benutzer `zyklus` aufrufen, mit demselben Datenbankpfad und derselben Adresse wie
im Dienst (sonst steht im Link `localhost`):

```bash
Z="sudo runuser -u zyklus -- env ZYKLUS_DB=/var/lib/zyklus/perioden.db ZYKLUS_PUBLIC_URL=https://zyklus.example.org/ python3 -I /opt/zyklus/server.py"
$Z --passwort anna                 # Passwort für ein Konto setzen (verdeckte Eingabe), meldet alle Geräte ab
$Z --einmal-link anna --minuten 60 # Link schicken, mit dem die Person ihr Passwort selbst setzt
```

Den Einmal-Link nimmst du, wenn jemand sein Passwort vergessen hat. So musst du kein Passwort über einen
Messenger schicken.

---

## Wie die Vorhersage rechnet

- **Zykluslänge**: Mittel der letzten 6 Zyklen. Ausreißer, meist eine vergessene Periode, fallen ab
  4 Zyklen heraus. Die **Streuung** fließt in die Spannen ein. Solange es wenige Zyklen sind, mischt
  die App eine Annahme von ±2 Tagen bei.
- **Eisprung** liegt eine **Gelbkörperphase** (Standard 14 Tage) vor der nächsten Periode. Ist der Eisprung
  per LH-Test oder Temperatur bestätigt, misst die App die Gelbkörperphase selbst.
- **Fruchtbare Tage**: Der Eisprungtag gilt als unsicher (Normalverteilung). Dazu kommen die
  Empfängnischancen je Tag vor dem Eisprung nach Wilcox et al., NEJM 1995. Daraus entstehen die Stufen
  *möglich* und *sehr fruchtbar*.
- **Bestätigter Eisprung** ersetzt die Schätzung:
  - **LH-Test**: Eisprung etwa einen Tag nach dem ersten positiven Test.
  - **Temperatur** (vereinfachte 3-über-6-Regel): drei Messungen über den sechs davor, die dritte mindestens 0,2 °C darüber.
  - **Schleim**: Spinnbarer oder wässriger Schleim am Tag selbst gilt als *sehr fruchtbar*.

Das alles bleibt eine Schätzung, siehe den Hinweis ganz oben.

---

## Entwicklung & Tests

```
server.py          Webserver, API, Datenbank, Zyklusberechnung (nur Standardbibliothek)
erinnerung.py      Push-Versand (RFC 8291/8292), braucht cryptography
static/            Oberfläche: index.html, app.js, style.css, Service Worker, Symbole
icon/              Generator für die App-Symbole (braucht rsvg-convert)
beispiele/         systemd-Units, Caddyfile, Sicherungsskript
test_*.py          Proben (siehe unten)
```

```bash
python3 test_berechnung.py        # Zyklusberechnung ohne Server
python3 test_api.py               # startet einen eigenen Server mit Wegwerf-Datenbank, ~190 Prüfungen
python3 test_push.py              # Push-Verschlüsselung und -Signatur (braucht cryptography)
```

Die Tests fassen deine echten Daten nicht an. `test_api.py` und `test_push.py` arbeiten in einem
temporären Ordner, der danach gelöscht wird.

Nach Änderungen an der Oberfläche die Versionsnummer `CACHE` in `static/sw.js` hochzählen.

---

## Fehlerbehebung (FAQ)

**Ich finde den Link fürs Admin-Passwort nicht mehr.**
Dienst neu starten (`sudo systemctl restart zyklus`), dann `journalctl -u zyklus -n 20`. Solange kein
Admin ein Passwort hat, kommt bei jedem Start ein neuer Link. Oder direkt
`… server.py --passwort admin` (siehe [Kommandozeile](#kommandozeile)).

**„Link ungültig, schon benutzt oder abgelaufen“.**
Der Link wurde schon benutzt, ist abgelaufen oder stammt aus einem älteren Start. Erzeuge einen neuen.

**Anmeldung klappt, aber ich bin sofort wieder abgemeldet / „zu viele Fehlversuche“ trifft alle.**
`ZYKLUS_PROXY` fehlt oder hat die falsche Adresse. Die App muss wissen, welcher Proxy die echte Adresse
der Besucher mitschickt. Bei Caddy auf demselben Rechner ist das `127.0.0.1`.

**„Der Erinnerungsdienst ist auf dem Server noch nicht eingerichtet.“**
Die Schlüssel fehlen. Mach Schritt 3 unter [Push-Erinnerungen](#push-erinnerungen-einrichten).

**Die Testnachricht kommt nicht an.**
`journalctl -u zyklus-erinnerung -n 20` zeigt, was passiert ist. Häufige Ursachen:

- Die Seite läuft ohne HTTPS.
- `ZYKLUS_PUBLIC_URL` ist nicht gesetzt. Dann warnt das Protokoll vor dem Absender.
- Die Firewall lässt keine ausgehenden Verbindungen zu den Push-Diensten durch.
- Auf dem iPhone ist die App nicht als Home-Bildschirm-App installiert.

**„Schreibzugriff nur aus der App“.**
Die Schnittstelle nimmt Schreibzugriffe nur mit dem Header `X-Requested-With: zyklus-app` an (Schutz vor
Fremdseiten). Eigene Skripte müssen ihn mitschicken.

**Kann ich die App ohne Proxy direkt ins Internet stellen?**
Nein. Der eingebaute Server kann kein HTTPS und ist nicht für den direkten Kontakt mit dem Internet
gebaut. Stell immer einen Proxy davor.

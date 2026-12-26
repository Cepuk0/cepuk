# Cepuk installieren

Cepuk läuft auf eurem eigenen Computer. Auch das Sprachmodell läuft dort, nichts von dem, was ihr
ihm sagt, geht in eine Cloud. Programmieren muss niemand können: eine Datei erledigt die ganze
Installation.

## Was der Computer braucht

| System | Nötig |
| --- | --- |
| Windows 10 (22H2) oder Windows 11 | Grafikkarte mit mindestens 6 GB Speicher, 16 GB Arbeitsspeicher |
| Linux | Grafikkarte mit mindestens 6 GB Speicher, 16 GB Arbeitsspeicher |
| Mac mit Apple-Prozessor (M1 oder neuer), ab macOS 14 | 16 GB Speicher empfohlen, 8 GB gehen |

Geladen werden je nach Modell 3 bis 19 GB. Die Installation prüft den Computer, bevor sie etwas
verändert. Reicht er nicht aus, sagt sie das und lässt nichts zurück.

## Windows

1. Das Archiv von https://github.com/Cepuk0/cepuk/releases/latest laden und entpacken (Rechtsklick, „Alle extrahieren“).
   Nehmt einen Ordner, in dem Cepuk bleiben kann.
2. Den Ordner `windows` öffnen und `Cepuk-Setup.cmd` doppelt anklicken.
3. Vielleicht warnt Windows vor einer Datei aus dem Internet: „Weitere Informationen“, dann
   „Trotzdem ausführen“.

## Linux und Mac

Das Archiv entpacken, im Cepuk-Ordner ein Terminal öffnen und eingeben:

```
bash install.sh
```

Unter Linux fragt die Installation von Ollama nach eurem Passwort.

## Was dann passiert

Die Installation legt ein eigenes Python in den Cepuk-Ordner, installiert Ollama (das Programm, das
das Modell ausführt), falls es fehlt, und lädt das eine Modell, das zu eurem Computer passt:

| Computer | Modell |
| --- | --- |
| Grafikkarte mit 6 bis 11 GB oder ein Mac mit 16 GB | `qwen3:8b` |
| Grafikkarte ab 12 GB oder ein Mac mit 24 GB | `qwen3:14b` |
| Grafikkarte ab 16 GB und 32 GB Arbeitsspeicher oder ein Mac mit 32 GB | `qwen3:30b-a3b-instruct-2507-q4_K_M` |
| ein schwächerer Computer | `qwen3.5:4b-q4_K_M` |

Danach startet Cepuk und der Chat öffnet sich im Browser. Später findet ihr ihn hier:

```
http://localhost:8000
```

Ein Symbol gibt es auch: unter Windows und auf dem Mac auf dem Desktop, unter Linux bei den
Programmen. Cepuk startet bei jeder Anmeldung von allein. Geht etwas schief, startet dieselbe Datei
noch einmal: sie macht dort weiter, wo sie aufgehört hat.

## Wenn der Computer zu schwach ist

Das kleinste Modell könnt ihr trotzdem ausprobieren, ab 8 GB Arbeitsspeicher:

```
bash install.sh --try-anyway
```

Unter Windows in einem Befehlsfenster im Cepuk-Ordner: `windows\Cepuk-Setup.cmd --try-anyway`.

Was euch erwartet, ehrlich gesagt. Ohne Grafikkarte rechnet allein der Prozessor:

- **Die Antwort kommt nicht sofort.** Auf einem Laptop von 2018 (Core i5, 8 GB Speicher) haben wir
  eine halbe bis anderthalb Minuten gewartet, auf einem alten MacBook mehrere Minuten.
- **Schwierige Aufgaben schafft es kaum:** lange Texte, Arbeiten in vielen Schritten, verwickelte
  Fragen. Es irrt sich öfter als ein großes Modell. Wichtiges bitte nachprüfen.
- **Einfaches klappt:** Einkaufsliste, Notizen, „merk dir“ und „wann kommt der Müll raus?“, das
  Wetter, eine kurze Frage, ein kurzer Glückwunsch. Etwas auf die Liste setzen geht sofort.
- **Manche Geduld braucht es nur einmal:** Euren Wohnort und was er sich merken soll, sagt ihr einmal,
  danach weiß er es.

Ob sich das lohnt, entscheidet ihr. Dem einen ist eine Minute zu lang, dem anderen reicht es völlig,
weil alles zu Hause bleibt. Probieren kostet nichts, und Cepuk lässt sich jederzeit wieder entfernen.

## Handy und Tablet

Zuerst kann nur dieser Computer Cepuk öffnen. Damit auch die Geräte aus eurem Heimnetz
hineinkommen, schreibt das in `config/cepuk.yaml` und startet Cepuk neu:

```
http:
  host: 0.0.0.0
```

Dann am Handy `http://` + die Adresse des Computers + `:8000` öffnen, zum Beispiel
`http://192.168.1.20:8000`. Bitte nur in einem Netz, dem ihr vertraut.

## Lampen, Rollläden, Heizung

Wenn ihr [Home Assistant](https://www.home-assistant.io) benutzt, kann Cepuk dessen Geräte lesen und
schalten. Öffnet in Home Assistant euer Profil, „Sicherheit“, und erstellt ein langlebiges
Zugriffstoken. Schreibt es mit der Adresse in `config/cepuk.yaml` und startet Cepuk neu:

```
home_assistant:
  url: http://homeassistant.local:8123
  token: "euer Token"
```

Dann sagt es einfach: „Welche Lampen sind an?“, „Mach die Rollläden im Schlafzimmer zu.“ Bevor Cepuk
etwas schaltet, fragt er; wenn ihr ihm mehr vertraut, darf er Lampen, Ventilatoren und Abspielgeräte
gleich schalten. Schlösser und Alarmanlagen fasst er nie an. Das Token ist ein Schlüssel zu eurem
Zuhause: Gebt diese Datei nicht weiter.

## Wo eure Daten liegen

Alles, was Cepuk sich merkt, bleibt auf diesem Computer: im Ordner `projects`, in Dateien namens
`memory.sqlite`. Das Internet wird nur dort benutzt, wo es nötig ist: zum Laden, für die
Wettervorhersage und einmal am Tag für die Frage, ob es eine neue Version gibt (`update: check: false` in `config/cepuk.yaml` schaltet das ab).
Ist eine neue Version da, schreibt Cepuk es einmal in den Chat; antworte „Ja“, und er aktualisiert sich.

## Starten, beenden, entfernen

Unter Linux und auf dem Mac, im Cepuk-Ordner:

```
bash run_agent.sh
bash stop_agent.sh
bash uninstall.sh
```

Unter Windows entfernt ihr Cepuk in den Einstellungen unter „Apps“ oder mit einem Doppelklick auf
`windows\Cepuk-Uninstall.cmd`. Ihr werdet gefragt, ob eure Daten bleiben sollen.

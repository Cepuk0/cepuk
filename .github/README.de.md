<p align="center"><img src="pictures/banner.jpg" alt="Cepuk — ein KI-Assistent bei dir zu Hause"></p>

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b> · <a href="README.ru.md">Русский</a></p>

**Eine KI für zu Hause: Sie läuft auf deinem eigenen Computer, versteht dich durch ihr Sprachmodell,
merkt sich, was dir wichtig ist — und sagt es, wenn sie etwas nicht versteht.**

> [!IMPORTANT]
> **Ohne gute Grafikkarte langsam.** Cepuk denkt auf deinem eigenen Computer, nicht in einem
> Rechenzentrum. Auf schwacher Hardware ist er **zurzeit sehr langsam**: Eine Antwort dauert eine halbe
> Minute bis mehrere Minuten, und schwierige Aufgaben schafft er dort kaum. Vielleicht wird das eines
> Tages viel schneller, aber noch ist es nicht so weit. Für ein richtiges Gespräch brauchst du eine
> Grafikkarte mit mindestens 6 GB Speicher oder einen Mac mit Apple-Prozessor; längere Aufgaben
> brauchen auch dort ihre Zeit.

[**Herunterladen**](https://github.com/Cepuk0/cepuk/releases/latest) ·
[Installation Schritt für Schritt](../docs/handbook/install.de.md) ·
[Film ansehen](https://www.youtube.com/shorts/ZNM7GlIVx1w) ·
[Fragen und Ideen](https://github.com/Cepuk0/cepuk/issues)

<p align="center"><img src="pictures/chat-de.jpg" alt="Drei Gespräche: Cepuk fragt vor dem Ausschalten nach, merkt sich den Lieblingstee und füllt die Einkaufsliste"></p>

<sub>Echte Antworten von Cepuk 1.1, gegeben von einem großen Modell auf einem Computer zu Hause; die Zahl
unter jeder Antwort zeigt, wie lange sie gedauert hat. Mit einem kleineren Modell sind die Antworten
einfacher. Das Tempo hängt von deiner Grafikkarte ab.</sub>

## Warum noch ein Assistent

- **Er gehört dir.** Das Modell läuft auf deinem Computer. Gespräche und Gedächtnis bleiben dort:
  kein Konto, kein Abo, keine Cloud, keine Telemetrie.
- **Du sprichst, wie du sprichst.** Das Modell findet heraus, was du meinst, das Programm darum
  herum führt nur aus. Ist Cepuk unsicher, stellt er eine Frage, statt „unbekannter Befehl“ zu sagen.
- **Er tut nicht so, als ob.** „Fertig“ heißt es nur, wenn das Programm es wirklich getan hat. Bevor
  er etwas löscht oder den Computer ausschaltet, zeigt er, was das bedeutet, und wartet auf dein Ja.
- **Deutsch, Englisch und Russisch**, alles im selben Chat.

## Was er kann

| | |
| --- | --- |
| **Merken** | Dinge über dich und dein Zuhause, deine Korrekturen, ganze Gespräche. Frag, was er weiß, oder sag ihm, dass er es vergessen soll. |
| **Dateien** | In einen Ordner schauen, aus einem Dokument antworten (Text, PDF, Word, Excel), schreiben, übersetzen, aufräumen. |
| **Bilder** | Schick ein Foto oder einen Screenshot: Er liest den Text und sagt, was zu sehen ist, wenn das Modell auf deinem Computer sehen kann. |
| **Dein Computer** | „Mach den Computer um 23 Uhr aus“, „Öffne Firefox“, „Mach leiser“. Vor dem Ausschalten fragt er nach. |
| **Alltag** | Notizen, Einkaufsliste, Wetter mit einem Tipp, was man anzieht. |
| **Home Assistant** | Liest, was deine Geräte melden, schaltet Licht, Rollläden und Heizung nach deinem Ja. Schlösser und Alarmanlagen bleiben bei dir. |
| **Stimme** | Sobald du Dienste für Spracherkennung und Sprachausgabe anschließt. |
| **Cepuk Mesh** | Ein Versuch, anfangs ausgeschaltet: Haushalte teilen *geprüfte Erfahrung*, nie persönliche Daten. Du siehst jede Karte, bevor sie hinausgeht. |
| **Plugins** | Für eigene Geräte und Programme: [docs/PLUGINS.md](../docs/PLUGINS.md) (englisch). |

## Installation

| System | Nötig |
| --- | --- |
| Windows 10 (22H2) oder Windows 11 | Grafikkarte mit mindestens 6 GB Speicher, 16 GB RAM |
| Linux | Grafikkarte mit mindestens 6 GB Speicher, 16 GB RAM |
| Mac mit Apple-Prozessor, macOS 14 oder neuer | 16 GB Speicher empfohlen, 8 GB gehen |

**Schwächerer Computer?** Ab 8 GB Arbeitsspeicher kannst du das kleinste Modell ausprobieren. Ehrlich
gesagt: Eine Antwort dauert eine halbe Minute bis mehrere Minuten, und schwierige Aufgaben schafft es
kaum. Einkaufsliste, Notizen, Wetter, „merk dir“ und kurze Fragen klappen. Ob dir das reicht,
entscheidest du: [wie es geht und was dich erwartet](../docs/handbook/install.de.md).

1. Lade `Cepuk-….zip` aus der [neuesten Version](https://github.com/Cepuk0/cepuk/releases/latest) und entpacke es dorthin, wo
   Cepuk bleiben darf.
2. **Windows:** Öffne den Ordner `windows` und starte `Cepuk-Setup.cmd` mit einem Doppelklick.
   **Linux und Mac:** Starte im Ordner `bash install.sh`.
3. Der Chat öffnet sich im Browser.

Der Installer prüft zuerst den Computer, richtet [Ollama](https://ollama.com) ein, falls es fehlt,
und lädt das eine Modell, das zu deinem Computer passt (3 bis 19 GB). Spätere Versionen kommen mit
einem Klick; jede ist signiert, und startet die neue nicht, kehrt Cepuk zur alten zurück.

Etwas klappt nicht? [Hilfe](../docs/handbook/help.de.md) oder eine
[Meldung hier](https://github.com/Cepuk0/cepuk/issues/new/choose).

## Was ins Internet geht

Nur das: die Downloads der Installation, die Wettervorhersage, einmal am Tag die Frage nach einer
neuen Version (`update: check: false` schaltet sie ab) und Mesh, falls du es einschaltest.

## Wo er heute steht

Cepuk ist jung. Ein kleines Modell versteht ab und zu etwas falsch, und die erste Antwort nach einer
Pause dauert länger. Versteht er dich falsch, sag es ihm: Er merkt sich die Korrektur. Am wenigsten
erprobt haben wir ihn auf Macs mit Apple-Prozessor und auf Windows mit Grafikkarte: Erzähl uns, wie es
dort läuft. Cepuk hat
keine eigene Anmeldung; lass ihn in deinem Heimnetz und stelle ihn nie offen ins Internet.

## Für Entwickler

Python (FastAPI), eine SQLite-Datei als Gedächtnis, einfache HTML-Seiten, ein lokales Modell über
Ollama. Kein Agenten-Framework. Auf Englisch: [wie er innen arbeitet](../docs/ARCHITECTURE.md),
[Karte aller Module](../docs/CODE_MAP.md),
[Einstellungen mit Erklärung](../config/cepuk.example.yaml),
[Mitmachen](../CONTRIBUTING.md), [Sicherheit](../SECURITY.md).

## Lizenz

Code: [Apache License 2.0](../LICENSE) · Dokumentation: [CC BY 4.0](../docs/LICENSE-docs.md) · Name,
Logo, Film und Klänge: [BRAND.md](../BRAND.md) · Bestandteile anderer:
[THIRD_PARTY.md](../THIRD_PARTY.md) · Wetterdaten von [Open-Meteo.com](https://open-meteo.com/).

*Cepuk* ist der Klang eines einzelnen Tropfens, der auf Metall fällt.

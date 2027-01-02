# Wenn etwas nicht klappt

## Cepuk antwortet nicht

1. Öffnet `http://localhost:8000/healthz` im Browser des Computers, auf dem Cepuk läuft. Steht dort
   `{"ok":true…`, dann läuft Cepuk und das Modell schweigt: schaut nach, ob Ollama gestartet ist.
2. Öffnet sich die Seite nicht, startet Cepuk: `bash run_agent.sh` im Cepuk-Ordner (Linux, Mac) oder
   unter Windows einmal ab- und wieder anmelden.
3. Startet Cepuk immer noch nicht, steht der Grund im Protokoll: ganz unten in der Datei
   `Cepuk/server.log` im Cepuk-Ordner.

## Cepuk hört eure Stimme nicht

1. Einmal auf „Mikrofon“ drücken, sprechen, noch einmal drücken.
2. Der Browser fragt, ob die Seite das Mikrofon benutzen darf: bitte zulassen. Wer früher abgelehnt
   hat, klickt auf das Zeichen links neben der Adresse und ändert dort die Erlaubnis.
3. Browser geben einer Seite das Mikrofon nur auf dem Computer selbst (`http://localhost:8000`) oder
   über eine sichere Adresse mit `https://`. Am Handy ohne `https://` kann der Knopf nicht gehen.
4. Die Spracherkennung ist ein eigener Dienst, den die Installation nicht mitbringt. Seine Adresse
   gehört in `config/cepuk.yaml` unter `models: stt:`, die der Sprachausgabe unter `tts:`. Ohne
   Adresse zeigt die Seite keine Sprachknöpfe.

## Cepuk ist langsam

Das Tempo hängt am Modell. Ohne passende Grafikkarte ist nur `qwen3.5:4b-q4_K_M` erträglich. Ein anderes
Modell wählt ihr mit der Zeile `model_profile:` in `config/cepuk.yaml`; alle Profile sind in
`config/cepuk.example.yaml` erklärt. Zum Profil gehört sein Modell: `ollama pull qwen3.5:4b-q4_K_M` lädt es.
Danach Cepuk neu starten. Die allererste Antwort nach einer Pause dauert immer länger, weil das
Modell erst in den Speicher geladen wird.

Wenn ein Gespräch eine Weile ruht, denkt Cepuk höchstens dreimal am Tag noch einmal darüber nach und
kommt darauf zurück, falls etwas Wichtiges fehlte. `think: between_talks: false` in
`config/cepuk.yaml` schaltet das ab; das entlastet einen langsamen Computer.

## Cepuk hat etwas vergessen

Sein Gedächtnis liegt im Ordner `projects`, in Dateien namens `memory.sqlite`. Solange ihr diesen
Ordner nicht löscht, ist es da; ein Update rührt es nie an. Weiß Cepuk plötzlich gar nichts mehr,
wurde er wahrscheinlich aus einem anderen Ordner gestartet. Für eine Kopie Cepuk beenden und den
Ordner `projects` auf eine andere Festplatte kopieren.

## Eine Excel-Tabelle prüfen oder erstellen

Hängt die Datei `.xlsx` mit der Büroklammer an und fragt in euren Worten: „Stimmen die Formeln?“ Cepuk nennt
die Zellen, deren Formel nicht zu den Nachbarn passt oder einen Wert auslässt. Sagt dann: „Korrigiere das und
mach ein Diagramm dazu“, und nach eurem „Ja“ erstellt er eine neue Datei mit Formeln und Diagramm. Eure bisherige
Datei bleibt, wie sie ist. Es geht auch ohne Datei: „Mach eine Tabelle mit den Punkten P1 bis P5, Soll, Ist und
Abweichung“.

Die fertige Datei steht direkt unter der Antwort, mit dem Knopf „Herunterladen“. Ist da kein Knopf, gibt es auch
keine Datei: Fragt noch einmal. Wichtige Rechnungen prüft bitte immer selbst. Bilder, bisherige Diagramme und
Makros kommen nicht in die neue Datei, Cepuk sagt es euch dann.

## Eine Datei in den Papierkorb legen

Fragt „Was belegt meine Festplatte?“ und nennt dann die Datei: „Lösche das alte Installationsprogramm aus
den Downloads“. Cepuk zeigt, welche Datei er gefunden hat, wie groß und wie alt sie ist, und legt sie erst
nach eurem „Ja“ in den Papierkorb. Jedes Mal nur eine Datei, keine Ordner, und nur der Besitzer kann darum
bitten. Endgültig löscht er eure Dateien nicht: Der Platz wird frei, wenn ihr den Papierkorb selbst leert,
und bis dahin lässt sich die Datei zurückholen.

## Den Computer steuern

Sagt Cepuk mit euren eigenen Worten, was ihr möchtet: „Schalte den Computer um 23 Uhr aus“, „starte in
zehn Minuten neu“, „öffne Firefox“, „öffne meine Downloads“, „Lautstärke 30“, „Ton aus“, „sperre den
Bildschirm“. Ein geplantes Ausschalten nehmt ihr mit „abbrechen“ zurück. Cepuk muss zur gewählten Zeit
laufen; hat der Computer da geschlafen, passiert später nichts. Windows und macOS lassen den Computer
an, wenn in einem Programm noch Ungespeichertes steht.

- **Cepuk sagt, die Steuerung sei ausgeschaltet.** Schreibt das in `config/cepuk.yaml` und startet Cepuk
  neu:

  ```yaml
  computer:
    control: true
  ```

  Neue Installationen haben es schon. `control: false` schaltet es aus. Wer diesem Cepuk schreiben darf,
  kann es benutzen, auch von anderen Geräten, falls ihr Cepuk für euer Heimnetz geöffnet habt.
- **Der Mac fragt um Erlaubnis.** Vor dem ersten Ausschalten fragt macOS, ob Cepuk „System Events“
  steuern darf: bitte zulassen. Später steht es in den Systemeinstellungen unter Datenschutz &
  Sicherheit, Automation.
- **„Das System erlaubt mir das nicht“ unter Linux.** Es ist noch jemand anderes angemeldet, oder der
  Administrator hat es verboten.
- **Es geht um einen Computer in einem anderen Zimmer.** Cepuk steuert nur den, auf dem er läuft.

## Das Symbol über dem Bildschirm (Windows)

Schaltet unter ⚙ „Symbol über dem Bildschirm“ ein, und zwar an dem Computer, auf dem Cepuk läuft.

- **Schreiben, ohne etwas zu öffnen.** Lasst die Maus auf dem Symbol ruhen: Daneben erscheint eine
  Sprechblase mit Cepuks letzten Worten und der Zeile „Nachricht schreiben“. Aus jedem Programm öffnet
  sie Strg+Alt+Leertaste. Enter schickt ab, Umschalt+Enter beginnt eine neue Zeile, Esc schließt sie.
- **Die Antwort hören.** Der Lautsprecher neben der Zeile schaltet das Vorlesen ein und aus. Es liest die
  Stimme von Windows, ohne Internet; Worte, die noch kommen, sind blasser. Weitere Sprachen gibt es in
  den Windows-Einstellungen unter „Sprache“.
- **Der Tropfen im Symbol.** Er schimmert, solange Cepuk nachdenkt. Grün: Er hat euch von sich aus
  geschrieben. Orange: Er wartet auf euer Ja oder Nein. Rot: Etwas hindert ihn an der Arbeit; lasst die
  Maus auf dem Symbol ruhen, dann sagt er was. Kann er es selbst richten, steht daneben „Beheben“.
- **Nach dem offenen Fenster fragen.** Das Auge neben der Zeile öffnet Cepuk das Fenster, in dem ihr
  arbeitet; die Sprechblase nennt es. Fragt zum Beispiel „Wo ändere ich hier die Blattgröße?“, dann liest
  er das Fenster und hilft weiter. Er schaut nur hin, wenn eure Frage dieses Fenster betrifft. Er macht
  kein Bild, liest keine Passwörter und bewahrt das Gelesene nicht auf; im Chat bleibt nur seine Antwort.
  Selbst drückt er im Fenster nichts. Ein zweiter Klick auf das Auge schließt es; am Anfang ist es zu.
  Manche Programme verraten Windows nicht, was in ihrem Fenster steht, dann sagt Cepuk das.
- **Das Chatfenster.** Ein Klick auf das Symbol öffnet daneben ein kleines Fenster, ein zweiter klappt es
  wieder ein; ⤢ darin öffnet das große. Das kleine braucht Edge, Chrome, Brave oder Vivaldi.
- **Verschieben und ausblenden.** Das Symbol lässt sich ziehen, die rechte Maustaste blendet es aus.
  Solange ein anderes Programm den ganzen Bildschirm füllt, etwa ein Film, versteckt es sich selbst. Auf
  den Bildschirm schaut Cepuk dabei nicht.

## Anleitungen eurer Programme

Cepuk kann die Anleitung eines Programms lesen, das ihr benutzt, und danach aus ihr antworten.

- **Darum bitten.** Schreibt zum Beispiel „Lerne das Programm QGIS“. Cepuk fragt nach Ja oder Nein, sucht
  die Anleitung im Internet und liest sie. Eine große dauert lange; ihr könnt weiterarbeiten, er meldet
  sich im Chat. Startet der Computer neu, nimmt er sie danach von selbst wieder vor.
- **Die Adresse geben.** Nicht jede Anleitung ist leicht zu finden. Schickt ihm dann die Adresse: „Lies die
  Anleitung von QGIS: https://…“. Es darf auch eine PDF sein. Liegt die PDF bei euch, hängt sie im Chat an
  und schreibt dazu, zu welchem Programm sie gehört.
- **Er bietet es selbst an.** Habt ihr mit ihm über ein Programm gesprochen, dessen Anleitung er nicht
  kennt, fragt er später einmal, ob er sie lesen soll. Ein Ja oder Nein genügt.
- **Fragen.** „Wie speichere ich in QGIS die Karte als PDF?“ Er sucht die passenden Kapitel und antwortet
  danach. Was nicht in der Anleitung steht, sagt er. Am besten passt die Sprache eures Programms.
- **Ansehen und vergessen.** „Welche Anleitungen hast du gelesen?“ und „Vergiss die Anleitung von QGIS“.
  Jede liegt für sich auf eurem Computer; eure Fragen gehen nirgendwohin.

## Erfahrungen mit anderen Häusern teilen (Mesh)

Ein Cepuk kann einem anderen geprüfte Erfahrung geben: was schiefging, was geholfen hat, wie man es
prüft. Mesh ist aus, bis ihr es einschaltet.

1. Sagt Cepuk: „Schalte Mesh ein“.
2. Erzählt ihm einen Fall mit euren Worten und bittet um eine Karte. Ihr seht sie ganz, und sie geht erst
   nach eurem Ja hinaus, mit dem nächsten Austausch, einmal pro Stunde.

Die Karten liegen auf der gemeinsamen Tafel mesh.cepuk.de, jeder kann sie lesen. Eine Karte mit Namen,
Adressen, Telefonnummern oder E-Mails schickt Cepuk deshalb nicht hinaus. Außer den erlaubten Karten sagt
er der Tafel unter einer zufälligen Nummer: einmal am Tag, dass euer Haus mitmacht, und ob eine fremde
Karte geholfen hat. Namen und Fragen sind nicht dabei; die Netzadresse ist wie bei jeder Webseite beim
Verbinden sichtbar, die Tafel schreibt sie nicht auf.

Fremde Karten werden nie als Programm ausgeführt. Cepuk probiert den Rat zuerst selbst aus und nutzt ihn
nicht, wenn er falsch oder gefährlich ist. „Wie läuft Mesh?“ zeigt, was gesendet und empfangen wurde und
wie viele Häuser mitmachen; „Schalte Mesh aus“ beendet es.

**Nur unter Freunden.** Statt der Tafel geht auch ein eigener privater Git-Speicher:

1. Einer von euch legt ein leeres **privates** Repository an, zum Beispiel bei GitHub, und gibt den
   anderen Schreibrechte.
2. Auf jedem Computer mit Cepuk muss git installiert sein und das Repository ohne Passwortfrage öffnen
   können. Probe: `git ls-remote ADRESSE` muss ohne Rückfrage antworten.
3. Tragt die Adresse in `config/cepuk.yaml` ein und startet Cepuk neu:

   ```yaml
   mesh:
     remote: https://github.com/du/unser-mesh.git
     house: nord         # der Name, den eure Freunde sehen; besser nicht der Familienname
   ```

4. Schaltet Mesh ein und macht Karten wie oben. Die Tafel wird dann gar nicht benutzt.

## Die Handy-App und eure anderen Computer

Die App ist für Android 8 oder neuer. Im Google-Store gibt es sie nicht: Euer eigener Cepuk gibt sie heraus, und sie
spricht nur mit ihm.

1. Öffnet am Computer im Chat die Einstellungen, „Zugriff“, „Cepuk auf dem Handy“, und haltet die Handykamera auf den Code.
2. Tippt auf der Seite, die aufgeht, auf „App herunterladen“, installiert sie, kommt zurück und tippt auf „App verbinden“.

**Der Helfer.** Schaltet ihn in der App ein; Android fragt nach dem Recht für Bedienungshilfen. Dann steht ein rundes Zeichen über
anderen Apps: antippen und sagen oder schreiben, was ihr wollt. Cepuk liest den Bildschirm als Text und drückt Schritt für Schritt.
Bevor er etwas sendet, kauft oder löscht, fragt er; Passwörter und Codes aus Nachrichten tippt ihr selbst. Sprechen braucht zu Hause einen Dienst für Spracherkennung, schreiben geht immer.

**Der Bildschirm eines Windows-Computers.** Einstellungen, „Zugriff“, „Geräte und Verbindung“, „Computer hinzufügen“. Das Programm zeigt
dort einen Code. Ansehen und Steuern sind zwei Rechte: Für das zweite drückt jemand an diesem Computer „Erlauben“. Man sieht dort
immer, wenn jemand zuschaut, daneben steht „Stopp“. Fenster des Administrators und der Sperrbildschirm bleiben bei euch.
Zweimal schnell auf das runde Zeichen tippen öffnet die Karte eurer Geräte, dreimal den Chat.

**Die App erneuern.** Tippt in den Einstellungen der App auf „App erneuern“. Sie lädt die neue Version von eurem Cepuk, fragt vor dem
Tausch und hebt die alte auf: Zurück geht es an derselben Stelle. Anmeldung und Einstellungen bleiben.

**Eine Datei schicken.** Wählt in der Galerie oder einer anderen App „Teilen“, „Cepuk“. Das Handy könnt ihr weglegen: Die Datei geht in Teilen
zu eurem Computer und macht nach einer Unterbrechung von selbst weiter. Steht da „Ist bei Cepuk“, tippt auf die Nachricht: Der Chat öffnet
sich mit dieser Datei, und ihr könnt fragen. Einen Tag lang geht es auch einfach so: „Was ist in dem Video, das ich dir geschickt habe?“ Die Dateien
liegen auf dem Computer im Ordner `projects/agent_core/files/inbox`, nach Tagen geordnet. Aus einem Video sieht Cepuk sechs Bilder an und hört die
ersten drei Minuten; dafür braucht der Computer das Programm ffmpeg und ein Modell, das Bilder sieht.

**Als Administrator.** Sagt „Öffne die Eingabeaufforderung als Administrator“. Cepuk fragt euch, danach fragt Windows am Bildschirm dieses Computers,
und „Ja“ kann dort nur ein Mensch drücken. Aus der Ferne lässt sich das nicht umgehen, und so ist es gedacht.

**Von unterwegs.** Richtet am Router WireGuard ein, für jedes Handy eine eigene Verbindung, und gebt der App die Datei oder den Code.
Öffnet nie den Port von Cepuk zum Internet.

**Wie schnell.** Mit einer starken Grafikkarte dauert ein Schritt wenige Sekunden. Ein kleines Modell auf einem schwachen
Computer braucht viel länger und macht mehr Fehler: Fangt mit kurzen Wünschen an.

## Nichts hilft

Schreibt uns auf GitHub: https://github.com/Cepuk0/cepuk/issues. Ist die Installation gescheitert, liegt auf dem
Desktop die Datei `Cepuk-install-report.txt`. Euer Name ist herausgenommen, schaut sie euch vor dem
Teilen aber bitte selbst an.

## Eine größere Aufgabe geben: die Werkstatt

Gibt es kein fertiges Werkzeug, schreibt Cepuk selbst ein Programm, startet es, liest die Fehler und bessert nach.
Zum Beispiel: „Rechne aus dieser Datei die Verkäufe pro Monat aus und mach Excel daraus“, „Schreib ein Programm, das
Fotos nach dem Datum benennt“, „Mach eine Stoppuhr-Seite für das Handy“. Sagt, was herauskommen soll, und hängt die
Datei an, wenn eine nötig ist.

Das Programm läuft an einem abgeschlossenen Ort: Es sieht nur Kopien der nötigen Dateien und kommt nicht ins
Internet, eure Dateien bleiben, wie sie sind. Das dauert Minuten, ohne Grafikkarte deutlich länger; „Stopp“ beendet
die Arbeit. Die fertigen Dateien könnt ihr unter der Antwort herunterladen, daneben steht ihr Ordner. Beim ersten Mal
lädt Cepuk das abgeschlossene Python aus dem Internet, 14 MB. Programme mit Fenstern und Apps für die Stores (`.apk`,
`.exe`) macht er noch nicht: Stattdessen entsteht eine Seite, die im Browser von Handy und Computer läuft. Wichtige
Zahlen bitte selbst prüfen.

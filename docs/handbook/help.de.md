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
   gehört in `config/cepuk.yaml` unter `models: stt:`.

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

## Erfahrungen mit Freunden teilen (Mesh)

Die Cepuks von Freunden können einander geprüfte Erfahrungen geben: was schiefging, was geholfen hat,
wie man es prüft. Mesh ist aus, bis ihr es einschaltet, und jede Karte seht ihr, bevor sie hinausgeht.
Sie reist über einen privaten Git-Speicher, der euch und euren Freunden gehört, nicht über uns.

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

4. Sagt Cepuk: „Schalte Mesh ein“. Erzählt ihm dann einen Fall mit euren Worten und bittet um eine
   Karte. Sie geht erst nach eurem Ja hinaus, mit dem nächsten Austausch, einmal pro Stunde.

Karten von Freunden werden nie als Programm ausgeführt. Cepuk probiert den Rat zuerst selbst aus und
nutzt ihn nicht, wenn er falsch oder gefährlich ist. „Wie läuft Mesh?“ zeigt, was gesendet und
empfangen wurde; „Schalte Mesh aus“ beendet es.

## Nichts hilft

Schreibt uns im Forum: https://forum.cepuk.de. Ist die Installation gescheitert, liegt auf dem
Desktop die Datei `Cepuk-install-report.txt`. Euer Name ist herausgenommen, schaut sie euch vor dem
Teilen aber bitte selbst an.

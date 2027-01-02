---
title: "Spec: Eigenes Obsidian-Plugin für das Terminal"
status: freigegeben
date: 2027-01-02
tasks: [a-4, a-8]
---

# Spec: Eigenes Obsidian-Plugin für das Terminal

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/`.

Der Mensch hat am 2027-01-02 ein eigenes Plugin samt Installation im Vault freigegeben. Was die Planungssitzung selbst entschieden hat, steht in Abschnitt 6.

## 1. Ziel

Im Terminal des Plugins „Herdr Mission Control“ (`herdr-obs`, geprüft mit 0.3.2) fügt Strg+Umschalt+V den Text genau einmal ein, und ein Klick auf einen Dateipfad zeigt die Datei in Obsidian, auch wenn sie außerhalb des Vaults liegt. `herdr-obs` selbst bleibt unverändert, damit ein Update nichts überschreibt.

**Nicht enthalten:** Bilder einfügen (geht schon), das Markieren und Kopieren in Herdr selbst, Pfade relativ zu einem Repo (`lean_herdr/…`), ganze Repos im Dateibaum (`b-15`), der Store von Obsidian, Obsidian auf dem Handy.

## 2. Aufbau

1. Das Plugin hat die Kennung und den Namen `lean-herdr` und liegt im Paket unter `lean_herdr/obsidian/`, mit `manifest.json` und `main.js`. Reines JavaScript ohne Build-Schritt und ohne Pakete. Terminal und Ansicht sind getrennte Teile, damit später weitere dazukommen können.
2. Es ist nur für den Desktop (`isDesktopOnly`), speichert keine Einstellungen, geht nicht ins Netz und ändert selbst keine Datei. Den Inhalt einer Datei liest es nur für die Ansicht aus Abschnitt 5.
3. Es findet das Terminal über die Ansicht vom Typ `herdr-terminal-view`, deren Feld `terminal` und die Klasse `herdr-terminal-host`. Ansichten, die später aufgehen oder ihr Terminal neu anlegen, zählen mit.
4. Fehlt davon etwas, zum Beispiel nach einem Update von `herdr-obs`, lässt es das Terminal in Ruhe und meldet das einmal je Start. Ist `herdr-obs` nicht installiert, meldet es nichts.
5. Beim Ausschalten nimmt es alles zurück, was es angemeldet hat.

## 3. Einfügen

1. Ursache: `herdr-obs` schreibt den Text bei Strg+Umschalt+V roh ins Terminal, verhindert aber das Einfügen des Browsers nicht. Der Text kommt zweimal an, beim ersten Mal ohne Schutz, und eine Shell kann mehrere Zeilen sofort ausführen.
2. Das Plugin fängt die Taste ab, bevor `herdr-obs` sie sieht, aber nur im Terminal. Das Einfügen des Browsers lässt es zu: Das geht durch xterm und ist geschützt („bracketed paste“), wenn das Programm im Terminal es unterstützt.
3. Enthält der Text Steuerzeichen (außer Tabulator und Zeilenumbruch) oder Zeichen, die die Schreibrichtung umkehren, nimmt das Plugin sie vor dem Einfügen heraus und nennt die Zahl. Sonst könnte ein Text den Schutz selbst beenden (`ESC[201~`), und sein Rest liefe als Eingabe. Umlaute und Emojis bleiben heil.
4. Alle anderen Tasten bleiben, wie sie sind, auch Strg+V und Strg+Umschalt+C.

## 4. Pfade

1. Ein Text wird nur dann zum Link, wenn es die Datei gibt. Im Vault sucht das Plugin nach den bekannten Pfaden und rät nicht, wo ein Name mit Leerzeichen endet. Treffen mehrere zu, gilt der längste.
2. Im Vault werden erkannt: der absolute Pfad, der Pfad mit `~/`, der Pfad ab dem Vault und der bloße Dateiname mit Endung. Ein Dateiname, den es mehrmals gibt, wird nur mit Pfad zum Link. Umlaute gelten in beiden Schreibweisen von Unicode.
3. Ein Pfad darf über Zeilen umbrechen. Herdr zeigt mehrere Panes nebeneinander in einem Terminal. Ein Umbruch wird deshalb nur innerhalb desselben Panes verfolgt, begrenzt durch die senkrechten Rahmenlinien.
4. Eine Zeilennummer dahinter (`:120`) gehört zum Link. Bei einer Notiz springt Obsidian an diese Zeile.
5. Notizen und andere Dateien, die Obsidian anzeigen kann, gehen in einem neuen Tab auf.
6. Außerhalb des Vaults wird jeder absolute Pfad und jeder mit `~/` erkannt, wenn es die Datei gibt, egal welches Programm ihn ausgibt und was davor oder dahinter steht: im Satz, in `Write(…)`, in einer Fehlermeldung oder in der Ausgabe einer Shell. Auch hier dürfen Leerzeichen und Umlaute vorkommen. Wo der Pfad endet, entscheidet, welche Datei es gibt, der längste Treffer gilt. Satzzeichen und Klammern dahinter gehören nicht dazu. Die Datei geht in der Ansicht aus Abschnitt 5 auf. Keine wird je ausgeführt oder an ein anderes Programm zum Öffnen gegeben.
7. Wo `herdr-obs` schon einen Link setzt, entsteht kein zweiter. Auch bei tausenden Dateien im Vault bleibt das Bewegen der Maus flüssig.
8. Ein Link liegt genau auf seinem Text, auch wenn davor Zeichen stehen, die zwei Spalten breit sind, etwa Emojis.
9. Pfade, die mit `//` beginnen, werden nie geprüft. Sie können auf ein anderes Gerät im Netz zeigen.

## 5. Dateien außerhalb des Vaults

1. Der Mensch will auch sie in Obsidian sehen (2027-01-02), zum Beispiel bei `Write(~/Scripts/lean-herdr/docs/specs/….md)`. Nach dem ersten Ausprobieren am selben Tag: Markdown soll wie eine normale Notiz aussehen. Obsidian kann das seit 1.14.4 selbst, das Plugin fragt dafür nach `file:` und dem echten Pfad. So öffnet es Notizen, Canvas, Bilder und PDF. Eine Notiz geht in der Leseansicht auf und lässt sich auf Bearbeiten umschalten. Dasselbe gilt für Dateien im Vault unter Ordnern mit Punkt, etwa `.lean-ctx/`.
2. Arten, die ein anderes Plugin anzeigt, öffnen dort, im Herdr-Vault in Omni Viewer (Hinweis des Menschen vom 2027-01-02), etwa JSON, TOML, YAML oder HTML. Jeder andere Text erscheint in einer eigenen Ansicht nur zum Lesen, als Code mit Zeilennummern, etwa Python. Steht eine Zeilennummer im Link, zeigt die eigene Ansicht auch JSON und TOML und springt dorthin, denn Ansichten anderer Plugins kennen keine Zeilen. Ein neuer Klick auf denselben Pfad lädt die Datei neu in denselben Tab. Ein älteres Obsidian zeigt alles in der eigenen Ansicht.
3. Die eigene Ansicht führt nichts aus und lädt nichts nach. Für Notizen und für Dateien in Ansichten anderer Plugins gilt das nicht: Obsidian behandelt sie wie eigene, Bilder aus dem Netz werden geladen, und andere Plugins sehen die Codeblöcke. Skripte in HTML führt Omni Viewer 0.13.1 nicht aus (im Code gelesen).
4. Der Tab nennt den ganzen Pfad und hat einen Knopf, der die Datei im Dateimanager zeigt. Ist sie kein Text oder größer als 2 MB, steht dort nur dieser Hinweis mit dem Knopf.
5. Gelesen wird eine Datei erst nach dem Klick. Davor prüft das Plugin nur, ob es sie gibt.

## 6. Ausliefern

1. Der Mensch will das Plugin mit lean-herdr ausliefern (2027-01-02). Es ist Teil des Pakets und damit bei jeder Installation von lean-herdr dabei.
2. `lean-herdr obsidian install` kopiert es nach `.obsidian/plugins/lean-herdr/` in den Vault, den die `config.toml` des Rechners nennt. Derselbe Befehl aktualisiert es später. Er antwortet wie die anderen Befehle mit einer JSON-Zeile: was er geschrieben hat, welche Version da ist, und wie man das Plugin in Obsidian einschaltet.
3. Er schreibt nur die Dateien des Plugins. Einschalten muss es der Mensch in Obsidian, die Liste der aktiven Plugins fasst der Befehl nie an. Ohne eingetragenen Vault oder ohne `.obsidian/` darin schreibt er nichts und nennt den Grund.
4. Hat jemand eine der Dateien im Vault geändert, bleibt sie stehen, und die Antwort nennt sie. `--force` überschreibt sie.
5. `lean-herdr workspace check` warnt, wenn das Plugin im Vault älter ist als das mitgelieferte. Ist es dort nicht installiert, sagt `check` nichts.
6. `orch` und die Worker dürfen den Befehl nicht ausführen, denn `.obsidian/` gehört dem Menschen.
7. README und INSTALL beschreiben Installation, Einschalten und Entfernen und nennen `herdr-obs` als Voraussetzung.

## 7. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Die Logik für Taste und Pfade steht in Funktionen, die ohne Obsidian laufen. Geprüft werden sie mit `node` aus pytest heraus, so wie das Repo sein JavaScript schon heute prüft. Fehlt `node`, werden diese Tests übersprungen. Jeder Punkt aus 2.4, 2.5, 3, 4, 5 und 6 hat einen Test. Die Tests zu 6 nutzen nur einen Vault in einem temporären Ordner.

**Nach dem Merge, durch die Planungssitzung:** Sie installiert das Plugin mit `lean-herdr obsidian install` im Herdr-Vault und schaltet es dort ein. Das hat der Mensch für diesen Vault freigegeben.

**Danach durch den Menschen:**

1. Strg+Umschalt+V fügt zwei Zeilen Text in einer Shell und in Claude Code je genau einmal ein.
2. Ein Klick auf `Lean-Herdr Todo.md` öffnet die Notiz.
3. Ein Klick auf einen umbrochenen Pfad öffnet die richtige Datei.
4. Ein Klick auf einen absoluten Pfad oder einen mit `~/` außerhalb des Vaults zeigt die Datei in einem Tab von Obsidian: einmal in `Write(~/Scripts/…)`, einmal mitten in einem Satz und einmal in der Ausgabe einer Shell.

## 8. Selbst entschieden

- **Das Einfügen des Browsers bleibt**, statt den Text selbst einzufügen. So braucht das Plugin keinen Zugriff auf die Zwischenablage.
- **Notizen außerhalb des Vaults** öffnen in der Leseansicht, nicht gleich zum Bearbeiten. Ein Agent kann dieselbe Datei gerade schreiben, und ein Tastendruck aus Versehen würde sie ändern.
- **Keine Verknüpfung der Repos in den Vault:** Obsidian würde sonst jede Datei darin in Suche und Graph aufnehmen. Ob ganze Repos im Dateibaum stehen sollen, klärt `b-15`.
- **Kein eigenes Repo:** Das Plugin bräuchte dafür eigene Releases und die Prüfung von Obsidian. Es liegt in einem Ordner für sich und hängt nicht an lean-herdr, lässt sich also später herauslösen.
- **Der Name `lean-herdr`** statt eines Namens nur fürs Terminal ist vom Menschen bestätigt (2027-01-02), denn als Zweites kommt ein Dateibaum für Repos dazu (`b-15`). Die Kennung eines Plugins später zu ändern hieße, es überall neu zu installieren.

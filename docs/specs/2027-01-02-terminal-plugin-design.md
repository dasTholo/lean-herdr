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

**Nicht enthalten:** Bilder einfügen (`a-5`), das Markieren und Kopieren in Herdr selbst, Dateien außerhalb des Vaults bearbeiten, Pfade relativ zu einem Repo (`lean_herdr/…`), ganze Repos im Dateibaum (`b-15`), ein Befehl zum Installieren, der Store von Obsidian, Obsidian auf dem Handy.

## 2. Aufbau

1. Das Plugin heißt `lean-herdr-terminal` und liegt im Repo unter `obsidian/lean-herdr-terminal/`, mit `manifest.json` und `main.js`. Reines JavaScript ohne Build-Schritt und ohne Pakete.
2. Es ist nur für den Desktop (`isDesktopOnly`), speichert keine Einstellungen, geht nicht ins Netz und ändert keine Datei. Den Inhalt einer Datei liest es nur für die Ansicht aus Abschnitt 5.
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

1. Der Mensch will auch sie in Obsidian sehen (2027-01-02), zum Beispiel bei `Write(~/Scripts/lean-herdr/docs/specs/….md)`. Obsidian selbst öffnet nur Dateien des Vaults. Das Plugin bringt deshalb eine eigene Ansicht mit, die eine solche Datei in einem Tab zeigt, nur zum Lesen. Dasselbe gilt für Dateien im Vault, die Obsidian nicht kennt, etwa unter `.lean-ctx/`.
2. Markdown erscheint formatiert, anderer Text als Code mit Zeilennummern. Steht eine Zeilennummer im Link, springt die Ansicht dorthin. Ein neuer Klick auf denselben Pfad lädt die Datei neu in denselben Tab.
3. Die Ansicht führt nichts aus und lädt nichts nach. Codeblöcke wie `dataviewjs` erscheinen als Text, eingebettetes HTML und Bilder aus dem Netz werden nicht geladen. Den Inhalt kann jedes Programm geschrieben haben.
4. Der Tab nennt den ganzen Pfad und hat einen Knopf, der die Datei im Dateimanager zeigt. Ist sie kein Text oder größer als 2 MB, steht dort nur dieser Hinweis mit dem Knopf.
5. Gelesen wird eine Datei erst nach dem Klick. Davor prüft das Plugin nur, ob es sie gibt.

## 6. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Die Logik für Taste, Pfade und das Entschärfen in 5.3 steht in Funktionen, die ohne Obsidian laufen. Geprüft werden sie mit `node` aus pytest heraus, so wie das Repo sein JavaScript schon heute prüft. Fehlt `node`, werden diese Tests übersprungen. Jeder Punkt aus 2.4, 2.5, 3, 4 und 5 hat einen Test.

**Nach dem Merge, durch die Planungssitzung:** Sie kopiert das Plugin in den Herdr-Vault unter `.obsidian/plugins/lean-herdr-terminal/` und schaltet es ein.

**Danach durch den Menschen:**

1. Strg+Umschalt+V fügt zwei Zeilen Text in einer Shell und in Claude Code je genau einmal ein.
2. Ein Klick auf `Lean-Herdr Todo.md` öffnet die Notiz.
3. Ein Klick auf einen umbrochenen Pfad öffnet die richtige Datei.
4. Ein Klick auf einen absoluten Pfad oder einen mit `~/` außerhalb des Vaults zeigt die Datei in einem Tab von Obsidian: einmal in `Write(~/Scripts/…)`, einmal mitten in einem Satz und einmal in der Ausgabe einer Shell.

## 7. Selbst entschieden

- **Das Einfügen des Browsers bleibt**, statt den Text selbst einzufügen. So braucht das Plugin keinen Zugriff auf die Zwischenablage.
- **Dateien außerhalb des Vaults** sind in Obsidian nur zum Lesen offen. Bearbeiten bräuchte einen Schutz davor, die Änderung eines Agents zu überschreiben, der dieselbe Datei gerade schreibt.
- **Keine Verknüpfung der Repos in den Vault:** Obsidian würde sonst jede Datei darin in Suche und Graph aufnehmen. Ob ganze Repos im Dateibaum stehen sollen, klärt `b-15`.
- **Kein Installationsbefehl:** Es gibt einen Vault, Kopieren reicht.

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

Im Terminal des Plugins „Herdr Mission Control“ (`herdr-obs`, geprüft mit 0.3.2) fügt Strg+Umschalt+V den Text genau einmal ein, und ein Klick auf einen Dateinamen öffnet die Notiz in Obsidian. `herdr-obs` selbst bleibt unverändert, damit ein Update nichts überschreibt.

**Nicht enthalten:** Bilder einfügen (`a-5`), das Markieren und Kopieren in Herdr selbst, ein Befehl zum Installieren, der Store von Obsidian, Obsidian auf dem Handy.

## 2. Aufbau

1. Das Plugin heißt `lean-herdr-terminal` und liegt im Repo unter `obsidian/lean-herdr-terminal/`, mit `manifest.json` und `main.js`. Reines JavaScript ohne Build-Schritt und ohne Pakete.
2. Es ist nur für den Desktop (`isDesktopOnly`), speichert keine Einstellungen, geht nicht ins Netz und liest nie Notiztexte, nur Pfade.
3. Es findet das Terminal über die Ansicht vom Typ `herdr-terminal-view`, deren Feld `terminal` und die Klasse `herdr-terminal-host`. Ansichten, die später aufgehen oder ihr Terminal neu anlegen, zählen mit.
4. Fehlt davon etwas, zum Beispiel nach einem Update von `herdr-obs`, lässt es das Terminal in Ruhe und meldet das einmal je Start. Ist `herdr-obs` nicht installiert, meldet es nichts.
5. Beim Ausschalten nimmt es alles zurück, was es angemeldet hat.

## 3. Einfügen

1. Ursache: `herdr-obs` schreibt den Text bei Strg+Umschalt+V roh ins Terminal, verhindert aber das Einfügen des Browsers nicht. Der Text kommt zweimal an, beim ersten Mal ohne Schutz, und eine Shell kann mehrere Zeilen sofort ausführen.
2. Das Plugin fängt die Taste ab, bevor `herdr-obs` sie sieht, aber nur im Terminal. Das Einfügen des Browsers lässt es zu: Das geht durch xterm und ist geschützt („bracketed paste“), wenn das Programm im Terminal es unterstützt.
3. Alle anderen Tasten bleiben, wie sie sind, auch Strg+V und Strg+Umschalt+C.

## 4. Pfade

1. Ein Text wird nur dann zum Link, wenn es die Datei im Vault gibt. Das Plugin sucht deshalb nach den bekannten Pfaden des Vaults und rät nicht, wo ein Name mit Leerzeichen endet. Treffen mehrere zu, gilt der längste.
2. Erkannt werden der absolute Pfad, der Pfad ab dem Vault und der bloße Dateiname mit Endung. Ein Dateiname, den es mehrmals gibt, wird nur mit Pfad zum Link. Umlaute gelten in beiden Schreibweisen von Unicode.
3. Ein Pfad darf über Zeilen umbrechen. Herdr zeigt mehrere Panes nebeneinander in einem Terminal. Ein Umbruch wird deshalb nur innerhalb desselben Panes verfolgt, begrenzt durch die senkrechten Rahmenlinien.
4. Eine Zeilennummer dahinter (`:120`) gehört zum Link. Bei einer Notiz springt Obsidian an diese Zeile.
5. Notizen und andere Dateien, die Obsidian anzeigen kann, gehen in einem neuen Tab auf.
6. Ein absoluter Pfad außerhalb des Vaults ohne Leerzeichen, den es gibt, wird im Dateimanager gezeigt. Er wird nie geöffnet oder ausgeführt, denn den Text im Terminal kann jedes Programm schreiben.
7. Wo `herdr-obs` schon einen Link setzt, entsteht kein zweiter. Auch bei tausenden Dateien im Vault bleibt das Bewegen der Maus flüssig.

## 5. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Die Logik für Taste und Pfade steht in Funktionen, die ohne Obsidian laufen. Geprüft werden sie mit `node` aus pytest heraus, so wie das Repo sein JavaScript schon heute prüft. Fehlt `node`, werden diese Tests übersprungen. Jeder Punkt aus 2.4, 2.5, 3 und 4 hat einen Test.

**Nach dem Merge, durch die Planungssitzung:** Sie kopiert das Plugin in den Herdr-Vault unter `.obsidian/plugins/lean-herdr-terminal/` und schaltet es ein.

**Danach durch den Menschen:**

1. Strg+Umschalt+V fügt zwei Zeilen Text in einer Shell und in Claude Code je genau einmal ein.
2. Ein Klick auf `Lean-Herdr Todo.md` öffnet die Notiz.
3. Ein Klick auf einen umbrochenen Pfad öffnet die richtige Datei.

## 6. Selbst entschieden

- **Das Einfügen des Browsers bleibt**, statt den Text selbst einzufügen. So braucht das Plugin keinen Zugriff auf die Zwischenablage.
- **Dateien außerhalb des Vaults** werden nur im Dateimanager gezeigt. Womit Code aufgeht, kann der Mensch später festlegen.
- **Kein Installationsbefehl:** Es gibt einen Vault, Kopieren reicht.

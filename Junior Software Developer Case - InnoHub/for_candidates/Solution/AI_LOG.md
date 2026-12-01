# AI Log

## Welche Tools ich benutzt habe

- **Claude Code** (in VS Code) – für fast alle Schritte: CSVs analysieren, Code schreiben und erklären lassen,
  testen, README formulieren.
- **Ollama mit llama3.2** – lokal, als LLM für die Klassifizierung der Kommentare (Schritt 4).
  Das ist Teil der Lösung, nicht ein Hilfsmittel beim Programmieren.

Die KI wurde benutzt für korr

## Wo die KI geholfen hat

| Bereich | Was die KI gemacht hat |
|---|---|
| Datenanalyse | Die CSVs durchsucht und Probleme gefunden, die ich übersehen hatte: US-Datumsformat mit dem Monat zuerst, Unix-Zeitstempel, kaputte Umlaute (`fÃ¼r`), Platzhalter wie `NULL` und `n/a`, 25 Kommentare ohne Post |
| Bereinigung | Funktionen für `Datum`, `Zeitstempel`, `Zahlen` und `Text` vorgeschlagen und an Kopien der Datenbank getestet |
|Vorschläge zur Klassifizierung|  Die KI schlug eine `Liste an Wörtern` vor, mit denen `automatisch` ein Kommentar als Nebenwirkung markiert wird. welches der Regel beiträgt, dass lieber zu viele Kommentare als Nebenwirkung geflagt werden, als zu wenig
| openFDA | Die richtige Abfrage mit `search` und `count` gefunden und gegen die echte API getestet |
| Report | Die einfache HTML-Seite in `report.py` |
|Prompt Erstellung| Die KI entwickelte den Grundaufbau vom `prompt` mit dem am Ende die Kommentare klassifiziert werden sollten.

## Was die KI falsch gemacht hat oder ich korrigieren musste

### 1. Zu kompliziertes Datenbankschema in den Datenimports

**Was passiert ist:** Der erste Entwurf hatte zusätzliche Spalten wie `post_code`, `campaign_code`für Kommentare, diese sind unnötig in der Datenbank

**Wie ich es gemerkt habe:** Beim Ansehen der Tabellen. Die Original-ID steckt schon in der Zahl
(`PO0011` → 11).

**Was ich gemacht habe:** Die Spalten entfernt. Die Zahl der Id aus der CSV ist jetzt direkt der Primärschlüssel.

### 2. Code komplizierter als nötig

**Was passiert ist:** Die KI verwendete für manche Vereinheitlichungen von Daten komplizierte regex, welche im Nachhinein unnötig kompliziert und schwer zu verstehen waren

**Wie ich es gemerkt habe:**: Code wurde unleserlich, kaum verständlich und somit auch nicht wartbar. Code der von einer KI geschrieben wurde und menschlich nicht mehr lesbar/nachvollziehbar ist vom Coder sollte nicht benutzt werden, da er schnelle Ergebnisse bringt, aber in der Zukunft unheimlich Probleme machen kann.

**Was ich gemacht habe:** Die Vereinheitlichung von Daten schaute ich mir selber an, da z.B das entfernen des . in Schreibweisen von Zahlen wie 25.000 eher simpler ist und nicht wie von der KI am Anfang implementiert Regex braucht.

### 3. Keine Limitierung bei der KI Begründung für Klassifizierungen

**Was passiert ist:** Die KI lies die `reason` für klassifizierte Kommentare ohne eine Wortbegrenzung

**Wie ich es gemerkt habe:** Die Klassifizierung braucht unfassbar lange.

**Was ich gemacht habe:** Im Prompt steht jetzt ausdrücklich, dass Pflicht ist und eine kurz gehalten werden soll, mit konkreter Wortbegrenzung




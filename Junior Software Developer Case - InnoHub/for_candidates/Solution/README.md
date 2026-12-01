# Probeaufgabe - Simon Adam

Eine kleine Pipeline, die die Social-Media-Exporte in eine saubere SQLite-Datenbank lädt,
die Kommentare mit einem lokalen LLM klassifiziert und das Ergebnis als HTML-Report ausgibt.

## Projektstruktur

```
Solution/
  main.py                 Schritt 1–3: CSVs laden, bereinigen, openFDA abfragen
  classification.py       Schritt 4: Kommentare mit dem LLM klassifizieren
  report.py               Schritt 5: output/report.html erzeugen
  prompts/
    classify_comment.txt  der Prompt für das LLM
  case_study.db           SQLite-Datenbank
  output/                 (Outputs werden in der Pipeline generiert)
    classified_comments.csv 
    report.html 
```

Die drei Hauptkomponenten sind bewusst getrennt. Der Import ist schnell und läuft bei jeder neuen Lieferung,
die Klassifizierung dauert lokal sehr lange und soll unabhängig davon laufen und abgebrochen werden können.
Der Report lässt sich jederzeit neu erzeugen, ohne etwas anderes anzufassen.

## Setup

Benötigt wird:

- Python 3.12 (es werden nur Module aus der Standardbibliothek benutzt, kein `pip install` nötig)
- [Ollama](https://ollama.com/download) mit dem Modell `llama3.2`

```powershell
ollama pull llama3.2
```

Ollama muss im Hintergrund laufen (unter Windows startet die App das automatisch, sonst `ollama serve`).

## Ausführen

Alle Befehle aus dem Ordner `Solution/`. Pro Lieferung sind es drei Schritte:

```powershell
py main.py ../data/delivery_1     # 1. laden, bereinigen, openFDA
py classification.py              # 2. neue Kommentare klassifizieren + CSV-Export

Alternativ: classification.py x   # x Ist die Anzahl an Kommentaren die in diesem Durchlauf klassifiziert werden sollen
py report.py                      # 3. Report erzeugen
start output\report.html          #    Report im Browser öffnen
```

Für die zweite Lieferung genauso, nur mit `../data/delivery_2`. Die Klassifizierung nimmt sich dann
automatisch nur die neuen und geänderten Kommentare vor.

### main.py – Import (Schritt 1–3)

```powershell
py main.py <ordner>
```

Liest alle CSVs im Ordner (`products`, `campaigns`, `posts`, `comments` – fehlt eine Datei, wie
`products.csv` in Delivery 2, wird sie übersprungen), bereinigt die Werte und schreibt sie in `case_study.db`.
Danach werden für neue Wirkstoffe die openFDA-Reaktionen geholt.

Die Reihenfolge ist wegen der Fremdschlüssel fest: Produkte → openFDA → Kampagnen → Posts → Kommentare.
Alles läuft in einer Transaktion: Bricht der Import mittendrin ab, wird nichts gespeichert.

Am Ende steht eine Zusammenfassung, z. B. für Delivery 1:

```
Ergebnis dieses Laufs:
  product                          3
  campaign                         9
  post                             72
  comment neu                      3005
  comment aktualisiert             0
  comment verworfen (Post fehlt)   25
  fda_reaction                     30
```

Ein zweiter Lauf mit demselben Ordner legt nichts doppelt an (alle Zahlen 0, außer den verworfenen Kommentaren).

### classification.py – LLM (Schritt 4)

```powershell
py classification.py        # alle Kommentare ohne Klassifizierung
py classification.py 20     # nur 20 Stück, zum Testen
```

Schickt jeden noch nicht klassifizierten Kommentar an Ollama und speichert das Ergebnis in `classification`.
Am Ende wird `output/classified_comments.csv` mit den Spalten
`comment_id, topic, sentiment, side_effect_flag, reason` geschrieben.

Das läuft lokal auf der CPU und dauert bei allen Kommentaren mehrere Stunden. Es kann jederzeit mit
`Strg+C` abgebrochen werden – nach jedem Kommentar wird gespeichert und beim nächsten Start geht es an der
gleichen Stelle weiter.

### report.py – Report (Schritt 5)

```powershell
py report.py
```

Liest die Datenbank und schreibt `output/report.html`. Kann jederzeit neu erzeugt werden, auch während die
Klassifizierung noch läuft – der Report zeigt dann den aktuellen Stand.

## Datenbank

```mermaid
erDiagram
    product_category ||--o{ product : ""
    ingredient       ||--o{ product : ""
    ingredient       ||--o{ fda_reaction : ""
    product          ||--o{ campaign : ""
    campaign         ||--o{ post : ""
    platform         ||--o{ post : ""
    post             ||--o{ comment : ""
    comment          ||--o| classification : ""
    topic            ||--o{ classification : ""
    sentiment        ||--o{ classification : ""

    product {
        int id PK
        text product_name
        int category_id FK
        text form
        int ingredient_id FK
        text strength
        date launch_date
    }
    campaign {
        int id PK
        int product_id FK
        text campaign_name
        date start_date
        date end_date
        int budget_eur
        int target_age_min
        int target_age_max
    }
    post {
        int id PK
        int campaign_id FK
        int platform_id FK
        datetime published_at
        int impressions
        int likes
    }
    comment {
        int id PK
        int post_id FK
        text author_handle
        datetime created_at
        datetime edited_at
        text comment_text
        int likes
    }
    classification {
        int id PK
        int comment_id FK
        int topic_id FK
        int sentiment_id FK
        int side_effect_flag
        text reason
    }
    fda_reaction {
        int id PK
        int ingredient_id FK
        text reaction
        int report_count
        text fetched_at
    }
    ingredient {
        int id PK
        text name
        text fda_term
    }
    product_category {
        int id PK
        text name
    }
    platform {
        int id PK
        text name
    }
    topic {
        int id PK
        text name
    }
    sentiment {
        int id PK
        text name
    }
```

Design Entscheidungen für die Datenbank:

- **IDs aus der CSV werden zum Primärschlüssel**, nur als Zahl: `P01` → 1, `PO0011` → 11, `CM001862` → 1862.
  So bleiben die IDs nachvollziehbar und ein Kommentar aus Delivery 2 trifft automatisch auf denselben Datensatz.
- **Plattform, Kategorie und Wirkstoff** sind eigene Tabellen, statt Text in jeder Zeile zu wiederholen.
  Neue Werte werden beim Import automatisch angelegt.
- **Topic und Sentiment** sind feste Lookup-Tabellen mit den Werten aus der Aufgabe.
- **Die Klassifizierung** liegt in einer eigenen Tabelle (1:1 zum Kommentar). Wird ein Kommentar geändert,
  wird nur seine Klassifizierung gelöscht – so weiß die Pipeline, was neu bewertet werden muss.
- Datumswerte werden als ISO-Text gespeichert (`2025-12-01`, `2025-12-01 14:30:00`), damit sie in SQLite
  richtig sortieren und verglichen werden können.

## Datenprobleme und was ich damit gemacht habe

Die CSV-Dateien selbst werden nie verändert, alles passiert beim Import.

| Problem | Beispiel | Lösung |
|---|---|---|
| IDs uneinheitlich | `P1` und `P01` (Kampagne C07) | nur die Zahl wird verwendet |
| Verschiedene Datumsformate | `2025-09-15`, `01.12.2025` | beide werden zu `YYYY-MM-DD` |
| Zeitstempel in 6 Formaten | `12/31/2025 02:16 PM`, `2026-01-04T18:49:00Z`, `1772068860` | alles wird zu `YYYY-MM-DD HH:MM:SS`. Wichtig: das US-Format hat den **Monat zuerst**, Unix-Zeitstempel sind UTC |
| Zahlen mit Tausenderpunkt | `25.000`, `86.073` | Punkte entfernen → 25000 |
| Fehlende Werte | leere `impressions` | werden `NULL`|
| Plattform-Schreibweisen | `Insta`, `IG`, `FB`, `YT`, kleingeschrieben | auf Facebook / Instagram / YouTube / TikTok vereinheitlicht |
| Doppelte Zeilen | Kampagne C05, Post PO0011, 75 Kommentare in Delivery 1 | existiert die ID schon, wird die Zeile übersprungen |
| HTML-Entities | `&lt;3`, `&amp;` | `html.unescape` → `<3`, `&` |
| Kaputte Umlaute | `fÃ¼r` | Text wird von Latin-1 zurück nach UTF-8 umgewandelt → `für` |
| Zeilenumbrüche / Leerzeichen im Text | | auf einfache Leerzeichen reduziert |
| Leere Kommentare | `""`, `NULL`, `n/a` (46 Stück) | werden gespeichert, aber nicht ans LLM geschickt, sondern direkt als `other` / `neutral` markiert |
| Wirkstoff und Dosis in einem Feld | `Diphenhydramine HCl 50 mg` | aufgeteilt in Wirkstoff (`Diphenhydramine HCl`) und Stärke (`50 mg`) |
| Salz-Zusatz im Wirkstoff | `HCl` | für die openFDA-Suche entfernt (`DIPHENHYDRAMINE`), sonst findet die API weniger |

### Kommentare, deren Post nicht existiert

> *Some comments point to posts that do not exist. What did you do with them, and why?*

Kommentare ohne passenden Post bzw. nicht existierenden Post werden verworfen.

Warum: Ohne Post gibt es keine Kampagne und kein Produkt. Der Kommentar lässt sich also keinem Produkt zuordnen
und kann somit auch nicht genutzt werden um zu analysieren welche eventuellen Nebenwirkungen bei einem Produkt vorhanden sind.

Auch wenn ein solcher Kommentar mögliche Nebenwirkungen beschreibt, ist er dennoch nicht nutzbar, da diese Nebenwirkung keinem spezifischen Produkt zugeschrieben werden kann.

### Delivery 2 und erneute Läufe

- Neue Datensätze werden eingefügt, bekannte übersprungen. Ein zweiter Lauf mit denselben Daten ändert nichts.
- Ein Kommentar, der mit **neuerem `edited_at`** wiederkommt, wird aktualisiert und seine alte Klassifizierung
  gelöscht. Beim selben Kommentar mit älterem oder gleichem Stand passiert nichts.
- Das LLM bekommt nur Kommentare **ohne Klassifizierung** – also genau die neuen und die geänderten.
- Ergebnis Delivery 2: 1 neue Kampagne, 14 Posts, 430 neue und 29 geänderte Kommentare.
  (In der Datei sind 30 Kommentare geändert, einer davon gehört aber zu einem fehlenden Post.)

## openFDA

Pro Wirkstoff gibt es genau eine Anfrage. openFDA zählt die Reaktionen selbst über den `count`-Parameter:

```
https://api.fda.gov/drug/event.json
  ?search=patient.drug.activesubstance.activesubstancename:"DIPHENHYDRAMINE"
  &count=patient.reaction.reactionmeddrapt.exact
  &limit=10
```

Gespeichert werden die Top 10 pro Wirkstoff in `fda_reaction`, zusammen mit dem Abrufdatum.
Hat ein Wirkstoff schon Einträge, wird die API nicht erneut gefragt. Ist openFDA nicht erreichbar, läuft die
Pipeline trotzdem weiter und versucht es beim nächsten Mal wieder.


## Klassifizierung mit dem LLM

- **Modell:** `llama3.2` lokal über Ollama. Kein API-Key, keine Kosten, die Kommentare verlassen den Rechner nicht.
  Das Modell steht in `classification.py` und lässt sich mit einer Zeile ändern.
- **Prompt:** in `prompts/classify_comment.txt`. Er bekommt zusätzlich Produktname und Anwendungsgebiet mit,
  damit z. B. „Sodbrennen ist weg“ bei Gastrelle nicht als Nebenwirkung gilt.
- Ollama wird mit `format: json` und `temperature: 0` aufgerufen, die Antwort wird geprüft
  (gültiges Topic? gültiges Sentiment?). Bei einer ungültigen Antwort wird einmal neu gefragt.

### Die Nebenwirkungs-Regel

„Never miss a possible side effect“ ist an drei Stellen umgesetzt:

1. Der Prompt sagt dem Modell ausdrücklich: im Zweifel markieren.
2. Eine **Stichwortliste** (deutsch und englisch, z. B. *übel, Kopfschmerz, Ausschlag, sick, dizzy*) läuft
   zusätzlich über jeden Kommentar. Findet sie etwas, das das LLM übersehen hat, wird der Kommentar trotzdem
   markiert.
3. Liefert das LLM gar keine brauchbare Antwort, wird der Kommentar zur manuellen Prüfung markiert statt
   übersprungen.

Ist das Flag gesetzt, wird das Topic immer auf `side_effect` gesetzt, wie in der Aufgabe gefordert.

### Vergleich mit `labelled_sample.csv` (Bonus A)

Ich habe die 20 gelabelten Kommentare durch die Klassifizierung geschickt (19, weil einer zu einem fehlenden
Post gehört) und zwei Modelle verglichen:

| | side_effect_flag | topic | sentiment |
|---|---|---|---|
| mistral (7B) | 19 / 19 | 16 / 19 | 16 / 19 |
| llama3.2 (3B) | 3 / 19 | 3 / 19 | 14 / 19 |

`mistral` lag fast immer richtig. Die Fehler beim Topic waren Kommentare über das Video oder die Musik der
Werbung („Hmm nice video 😄“), die das Modell als `effect` statt `other` eingestuft hat.

`llama3.2` übersieht keine Nebenwirkung, markiert aber fast jeden Kommentar – auch „Is there a bigger pack?“.
Das erfüllt die Regel, macht die Prüfliste aber sehr lang. Für einen echten Einsatz würde ich das größere
Modell nehmen oder ein Cloud-Modell.

## Report

`report.py` erzeugt eine einfache statische HTML-Seite (`output/report.html`) mit:

1. Stimmung pro Kampagne (positiv / neutral / negativ, Anteil negativ)
2. Anzahl der Kommentare mit möglicher Nebenwirkung pro Produkt, daneben die häufigsten openFDA-Reaktionen
   des Wirkstoffs
3. Die Liste „Zur manuellen Prüfung“ mit allen markierten Kommentaren, jeweils mit Post, Plattform, Kampagne
   und Produkt

Eine html Datei wurde genommen, da diese für den Zeitdruck simpel war und trotzdem übersichtlich ist, ohne viel grafischen Zusatz.

## Was ich mit mehr Zeit machen würde

- **Kommentare ohne Post** nicht verwerfen, sondern separat speichern und trotzdem klassifizieren (siehe oben).
- **Klassifizierung beschleunigen:** mehrere Anfragen parallel an Ollama schicken. Die Kenntnis hierzu fehlt mir jedoch, dies mir in dieser Woche anzueignen
- **Tests** für die Bereinigungsfunktionen (`normalize_date`, `normalize_number`, …) mit pytest.
- **Die Bonusaufgaben** Die Bonusaufgaben würde ich gerne ins Projekt mit übernehmen, da ich eine 1 Wochen lange frist für diese Aufgabe habe, ist es mir jedoch wirklich nicht möglich, dies jetzt tun.
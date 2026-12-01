"""Schritt 4: Kommentare mit einem LLM klassifizieren (topic, sentiment, side_effect_flag, reason).

Aufruf aus dem Ordner Solution/:
    py classification.py            # alle Kommentare ohne Klassifizierung
    py classification.py 20         # nur 20 Kommentare (zum Testen)

LLM: lokales Ollama (http://localhost:11434), Modell: llama3.2 (vorher einmal: ollama pull llama3.2).
Es werden nur Kommentare an das LLM geschickt, die noch keine Klassifizierung haben.
Das sind neue Kommentare und geänderte (import.py löscht bei Änderung die alte Klassifizierung).
"""

import csv
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "case_study.db"
PROMPT_FILE = BASE_DIR / "prompts" / "classify_comment.txt"
OUTPUT_CSV = BASE_DIR / "output" / "classified_comments.csv"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.2"

TOPICS = ["effect", "side_effect", "price_availability", "usage_question", "other", "spam"]
SENTIMENTS = ["positive", "neutral", "negative"]

# Platzhalter aus dem Export
EMPTY_TEXTS = ["", "null", "n/a"]

# Sicherheitsnetz: Findet sich eines dieser Wörter im Kommentar, wird er immer markiert,
# auch wenn das LLM nichts erkannt hat ("never miss a side effect", Fehlalarm ist ok).
SIDE_EFFECT_WORDS = [
    "nebenwirkung", "side effect", "übel", "nausea", "nauseous", "kopfschmerz", "headache",
    "schwindel", "dizzy", "benommen", "groggy", "drowsy", "ausschlag", "rash", "brennt",
    "brennen", "burning", "allerg", "durchfall", "diarrh", "verstopf", "constipat",
    "erbrech", "vomit", "herzrasen", "palpitation", "trockener mund", "dry mouth",
    "bauchschmerz", "magenschmerz", "stomach ache", "krankenhaus", "hospital", "notaufnahme",
    "sick", "unwohl", "mir war schlecht", "mir ist schlecht", "tired", "müde",
]


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

def load_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


def ask_llm(prompt: str) -> str:
    body = json.dumps({
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "format": "json",               
        "stream": False,
        "options": {"temperature": 0},  # möglichst gleiche Antwort bei gleichem Kommentar
    }).encode("utf-8")
    request = urllib.request.Request(OLLAMA_URL, data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)["response"]


def parse_answer(answer: str) -> dict | None:
    # Prüft die LLM-Antwort. Ungültige Antwort -> None
    try:
        data = json.loads(answer)
    except json.JSONDecodeError:
        return None
    topic = str(data.get("topic", "")).strip().lower()
    sentiment = str(data.get("sentiment", "")).strip().lower()
    flag = data.get("side_effect_flag")
    if isinstance(flag, str):
        flag = flag.strip().lower() == "true"
    if topic not in TOPICS or sentiment not in SENTIMENTS or not isinstance(flag, bool):
        return None
    return {"topic": topic, "sentiment": sentiment, "side_effect_flag": flag,
            "reason": str(data.get("reason", "")).strip()}


def classify(product: str, category: str, comment_text: str, prompt_template: str) -> dict:
    prompt = prompt_template.format(product=product, category=category, comment=comment_text)

    result = None
    for _ in range(2):  # bei ungültiger Antwort einmal neu versuchen
        result = parse_answer(ask_llm(prompt))
        if result:
            break

    if result is None:
        # LLM liefert nichts Brauchbares -> sicherheitshalber zur manuellen Prüfung markieren
        result = {"topic": "side_effect", "sentiment": "neutral", "side_effect_flag": True,
                  "reason": "LLM-Antwort ungültig, bitte manuell prüfen"}

    # Sicherheitsnetz: Stichwort gefunden, aber LLM hat nicht markiert
    # 'Sodbrennen' ist das, wogegen Gastrelle hilft, und keine Nebenwirkung
    text = comment_text.lower().replace("sodbrennen", "")
    found = [w for w in SIDE_EFFECT_WORDS if w in text]
    if found and not result["side_effect_flag"]:
        result["side_effect_flag"] = True
        result["reason"] = f"Stichwort '{found[0]}' gefunden. LLM: {result['reason']}"

    # Regel aus der Aufgabe: mögliche Nebenwirkung -> topic ist side_effect
    if result["side_effect_flag"]:
        result["topic"] = "side_effect"
    return result


# ---------------------------------------------------------------------------
# Datenbank
# ---------------------------------------------------------------------------

def lookup_ids(cursor: sqlite3.Cursor, table: str) -> dict[str, int]:
    # 'side_effect' -> 2 usw.
    return {name: id_ for id_, name in cursor.execute(f"SELECT id, name FROM {table}")}


def classify_new_comments(conn: sqlite3.Connection, limit: int | None = None) -> int:
    cursor = conn.cursor()
    topic_ids = lookup_ids(cursor, "topic")
    sentiment_ids = lookup_ids(cursor, "sentiment")
    prompt_template = load_prompt()

    # Nur Kommentare ohne Klassifizierung = neue oder geänderte
    sql = """
        SELECT c.id, c.comment_text, p.product_name, pc.name
        FROM comment c
        JOIN post po     ON po.id = c.post_id
        JOIN campaign ca ON ca.id = po.campaign_id
        JOIN product p   ON p.id = ca.product_id
        JOIN product_category pc ON pc.id = p.category_id
        LEFT JOIN classification cl ON cl.comment_id = c.id
        WHERE cl.id IS NULL
        ORDER BY c.id
    """
    todo = cursor.execute(sql).fetchall()
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} Kommentare zu klassifizieren (Modell: {OLLAMA_MODEL})")

    done = 0
    for comment_id, comment_text, product, category in todo:
        if comment_text.strip().lower() in EMPTY_TEXTS:
            # leerer Kommentar oder Platzhalter: kein LLM-Aufruf nötig
            result = {"topic": "other", "sentiment": "neutral", "side_effect_flag": False,
                      "reason": "Leerer Kommentar"}
        else:
            result = classify(product, category, comment_text, prompt_template)

        cursor.execute(
            "INSERT INTO classification (comment_id, topic_id, sentiment_id, side_effect_flag, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (comment_id, topic_ids[result["topic"]], sentiment_ids[result["sentiment"]],
             int(result["side_effect_flag"]), result["reason"]),
        )
        conn.commit()  # nach jedem Kommentar speichern: bei Abbruch geht nichts verloren
        done += 1
        if done % 25 == 0 or done == len(todo):
            print(f"  {done}/{len(todo)} klassifiziert")
    return done


def export_csv(conn: sqlite3.Connection):
    # output/classified_comments.csv mit genau diesen Spalten:
    # comment_id, topic, sentiment, side_effect_flag, reason
    rows = conn.execute("""
        SELECT cl.comment_id, t.name, s.name, cl.side_effect_flag, cl.reason
        FROM classification cl
        JOIN topic t     ON t.id = cl.topic_id
        JOIN sentiment s ON s.id = cl.sentiment_id
        ORDER BY cl.comment_id
    """).fetchall()

    OUTPUT_CSV.parent.mkdir(exist_ok=True)
    with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["comment_id", "topic", "sentiment", "side_effect_flag", "reason"])
        for comment_id, topic, sentiment, flag, reason in rows:
            # 1862 -> 'CM001862' (wie in der Original-CSV)
            writer.writerow([f"CM{comment_id:06d}", topic, sentiment,
                             "true" if flag else "false", reason])
    print(f"{len(rows)} Zeilen exportiert nach {OUTPUT_CSV}")


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    conn = sqlite3.connect(DEFAULT_DB)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        classify_new_comments(conn, limit)
    except urllib.error.URLError as e:
        print(f"Ollama nicht erreichbar ({e.reason}). Läuft 'ollama serve'?")
        return 1
    finally:
        export_csv(conn)
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

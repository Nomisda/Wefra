"""Schritt 5: Report als einfache HTML-Seite.

Aufruf aus dem Ordner Solution/:
    py report.py
Danach output/report.html im Browser öffnen.
"""

import sqlite3
from datetime import datetime
from html import escape
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "case_study.db"
REPORT_FILE = BASE_DIR / "output" / "report.html"


def table(headers: list[str], rows: list[list]) -> str:
    # Baut eine HTML-Tabelle. Alle Werte werden escaped (Kommentare können < > & enthalten)
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = ""
    for row in rows:
        body += "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>\n"
    if not rows:
        body = f'<tr><td colspan="{len(headers)}">Keine Daten</td></tr>'
    return f"<table>\n<tr>{head}</tr>\n{body}</table>"


def sentiment_per_campaign(cursor: sqlite3.Cursor) -> str:
    rows = cursor.execute("""
        SELECT ca.id, ca.campaign_name, p.product_name,
               SUM(CASE WHEN s.name = 'positive' THEN 1 ELSE 0 END),
               SUM(CASE WHEN s.name = 'neutral'  THEN 1 ELSE 0 END),
               SUM(CASE WHEN s.name = 'negative' THEN 1 ELSE 0 END),
               COUNT(cl.id)
        FROM campaign ca
        JOIN product p              ON p.id = ca.product_id
        LEFT JOIN post po           ON po.campaign_id = ca.id
        LEFT JOIN comment c         ON c.post_id = po.id
        LEFT JOIN classification cl ON cl.comment_id = c.id
        LEFT JOIN sentiment s       ON s.id = cl.sentiment_id
        GROUP BY ca.id
        ORDER BY ca.id
    """).fetchall()

    result = []
    for campaign_id, name, product, pos, neu, neg, total in rows:
        negative_share = f"{neg / total * 100:.0f} %" if total else "-"
        result.append([f"C{campaign_id:02d}", name, product, pos, neu, neg, total, negative_share])
    return table(["Kampagne", "Name", "Produkt", "positiv", "neutral", "negativ", "gesamt", "Anteil negativ"],
                 result)


def side_effects_per_product(cursor: sqlite3.Cursor) -> str:
    products = cursor.execute("""
        SELECT p.id, p.product_name, i.name, i.id,
               SUM(CASE WHEN cl.side_effect_flag = 1 THEN 1 ELSE 0 END),
               COUNT(cl.id)
        FROM product p
        JOIN ingredient i           ON i.id = p.ingredient_id
        LEFT JOIN campaign ca       ON ca.product_id = p.id
        LEFT JOIN post po           ON po.campaign_id = ca.id
        LEFT JOIN comment c         ON c.post_id = po.id
        LEFT JOIN classification cl ON cl.comment_id = c.id
        GROUP BY p.id
        ORDER BY p.id
    """).fetchall()

    result = []
    for product_id, product, ingredient, ingredient_id, flagged, total in products:
        reactions = cursor.execute(
            "SELECT reaction, report_count FROM fda_reaction WHERE ingredient_id = ? "
            "ORDER BY report_count DESC", (ingredient_id,)).fetchall()
        fda_text = ", ".join(f"{r.lower()} ({n})" for r, n in reactions) or "keine Daten"
        result.append([product, ingredient, flagged, total, fda_text])
    return table(["Produkt", "Wirkstoff", "Kommentare mit mögl. Nebenwirkung", "klassifiziert",
                  "openFDA: häufigste gemeldete Reaktionen (Anzahl Meldungen)"], result)


def review_list(cursor: sqlite3.Cursor) -> tuple[str, int]:
    rows = cursor.execute("""
        SELECT c.id, c.created_at, p.product_name, ca.id, ca.campaign_name,
               po.id, pl.name, c.comment_text, cl.reason
        FROM classification cl
        JOIN comment c   ON c.id = cl.comment_id
        JOIN post po     ON po.id = c.post_id
        JOIN platform pl ON pl.id = po.platform_id
        JOIN campaign ca ON ca.id = po.campaign_id
        JOIN product p   ON p.id = ca.product_id
        WHERE cl.side_effect_flag = 1
        ORDER BY p.product_name, c.created_at
    """).fetchall()

    result = []
    for comment_id, created, product, campaign_id, campaign, post_id, platform, text, reason in rows:
        result.append([f"CM{comment_id:06d}", (created or "")[:16], product,
                       f"C{campaign_id:02d} {campaign}", f"PO{post_id:04d} ({platform})", text, reason])
    html_table = table(["Kommentar", "Datum", "Produkt", "Kampagne", "Post", "Text", "Grund"], result)
    return html_table, len(rows)


def build_report(conn: sqlite3.Connection):
    cursor = conn.cursor()
    total = cursor.execute("SELECT COUNT(*) FROM comment").fetchone()[0]
    classified = cursor.execute("SELECT COUNT(*) FROM classification").fetchone()[0]
    review_table, review_count = review_list(cursor)

    page = f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Halvoria Pharma - Kommentar-Report</title>
<style>
  body {{ font-family: Arial, sans-serif; font-size: 14px; margin: 20px; color: #222; }}
  h1 {{ font-size: 20px; }}
  h2 {{ font-size: 16px; margin-top: 30px; }}
  table {{ border-collapse: collapse; margin-bottom: 10px; }}
  th, td {{ border: 1px solid #999; padding: 4px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #eee; }}
  .small {{ color: #666; font-size: 12px; }}
</style>
</head>
<body>

<h1>Halvoria Pharma - Kommentare zu den Social-Media-Kampagnen</h1>
<p class="small">Stand: {datetime.now():%d.%m.%Y %H:%M} &middot; {classified} von {total} Kommentaren klassifiziert</p>

<h2>1. Stimmung pro Kampagne</h2>
{sentiment_per_campaign(cursor)}

<h2>2. Mögliche Nebenwirkungen pro Produkt</h2>
{side_effects_per_product(cursor)}
<p class="small">openFDA zählt Meldungen, in denen der Wirkstoff vorkommt (auch andere Darreichungsformen und
Kombinationen mit anderen Medikamenten). Die Zahlen sind kein Beweis, dass der Wirkstoff die Reaktion verursacht.</p>

<h2>3. Zur manuellen Prüfung ({review_count})</h2>
<p class="small">Alle Kommentare, die eine mögliche Nebenwirkung beschreiben. Im Zweifel wurde markiert.</p>
{review_table}

</body>
</html>
"""
    REPORT_FILE.parent.mkdir(exist_ok=True)
    REPORT_FILE.write_text(page, encoding="utf-8")
    print(f"Report geschrieben: {REPORT_FILE}")


def main():
    conn = sqlite3.connect(DEFAULT_DB)
    try:
        build_report(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()

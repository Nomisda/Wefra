
import argparse
import csv
import html
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "case_study.db"

def normalize_id(id_str: str) -> int:
    # 'P01' -> 1
    # 'PO0011' -> 11
    # 'CM001862' -> 1862
    match = re.search(r'\d+', id_str)
    if match:
        return int(match.group())
    else:
        raise ValueError(f"Ungültige ID: {id_str}")


def normalize_date(date_str: str) -> str | None:
    # '2025-09-15' / '01.12.2025' -> '2025-12-01', leer -> None
    date_str = date_str.strip()
    if date_str == "":
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Ungültiges Datum: {date_str}")

def normalize_datetime(dateTime_str: str) -> str | None:
    # Zeitstempel mit Uhrzeit -> 'YYYY-MM-DD HH:MM:SS', leer -> None
    dateTime = dateTime_str.strip()
    if dateTime == "":
        return None
    if dateTime.isdigit():  # Unix-Timestamp, z. B. '1772068860' (UTC)
        dt = datetime.fromtimestamp(int(dateTime), tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S") 
    for fmt in ("%Y-%m-%d %H:%M:%S",    # 2026-05-25 20:33:00
                "%Y-%m-%d %H:%M",       # 2025-10-20 17:03
                "%Y-%m-%dT%H:%M:%SZ",   # 2026-01-04T18:49:00Z
                "%d.%m.%Y %H:%M",       # 02.09.2026 16:56
                "%m/%d/%Y %I:%M %p"):   # 12/31/2025 02:16 PM (US: Monat zuerst!)
        try:
            return datetime.strptime(dateTime, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"Ungültiger Zeitstempel: {dateTime}")


def normalize_number(num_str: str) -> int :
    # '25.000' -> 25000, '86.073' -> 86073, leer -> None
    num_str = num_str.strip().replace('.', '').replace(',', '')
    if num_str == "":
        return None
    try:
        return int(num_str)
    except ValueError:
        raise ValueError(f"Ungültige Zahl: {num_str}")


def normalize_platform(platform_str: str) -> str:
    platform_str = platform_str.strip().lower()
    if platform_str in ("facebook", "fb"):
        return "Facebook"
    elif platform_str in ("instagram", "insta", "ig"):
        return "Instagram"
    elif platform_str in ("youtube", "yt"):
        return "YouTube"
    elif platform_str in ("tiktok", "tik tok"):
        return "TikTok"
    else:
        raise ValueError(f"Unbekannte Plattform: {platform_str}")

def split_age_range(age_range_str: str) -> tuple[int, int]:
    parts = age_range_str.split('-')
    if len(parts) != 2:
        raise ValueError(f"Ungültiger Altersbereich: {age_range_str}")
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        raise ValueError(f"Ungültiger Altersbereich: {age_range_str}")

def split_ingredient(ingredient_str: str) -> tuple[str, str | None]:
    # 'Diphenhydramine HCl 50 mg' -> ('Diphenhydramine HCl', '50 mg')
    # 'hydrocortisone 1%'         -> ('Hydrocortisone', '1%')
    words = ingredient_str.split()
    for i, word in enumerate(words):
        if word[0].isdigit():  # ab der ersten Zahl beginnt die Dosis
            name = " ".join(words[:i])
            strength = " ".join(words[i:])
            return name[0].upper() + name[1:], strength
    name = " ".join(words)
    return name[0].upper() + name[1:], None


def fda_search_term(ingredient_name: str) -> str:
    # Für openFDA ohne Salz-Zusatz: 'Diphenhydramine HCl' -> 'DIPHENHYDRAMINE'
    words = [w for w in ingredient_name.upper().split() if w not in ("HCL", "HYDROCHLORIDE")]
    return " ".join(words)


def clean_text(text: str) -> str:
    # '&lt;3' -> '<3', '&amp;' -> '&'
    text = html.unescape(text)
    # kaputte Umlaute reparieren: 'fÃ¼r' -> 'für'
    if "Ã" in text or "â" in text or "ð" in text:
        try:
            text = text.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    # Zeilenumbrüche und mehrfache Leerzeichen entfernen
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Laden aus den CSV-Dateien und Einfügen in die Datenbank
# ---------------------------------------------------------------------------

#checken ob ein Datensatz mit der gegebenen ID in der Tabelle existiert (Hilfsmethode weil sauberer)
def exists(cursor: sqlite3.Cursor, table: str, id_: int) -> bool:
    return cursor.execute(f"SELECT 1 FROM {table} WHERE id = ?", (id_,)).fetchone() is not None

def get_or_create(cursor: sqlite3.Cursor, table: str, name: str) -> int:
    # ID aus Lookup-Tabelle holen, neu anlegen falls noch nicht vorhanden
    row = cursor.execute(f"SELECT id FROM {table} WHERE name = ?", (name,)).fetchone()
    if row:
        return row[0]
    cursor.execute(f"INSERT INTO {table} (name) VALUES (?)", (name,))
    return cursor.lastrowid



#all fields from campaign in database
# CSV-Spalte   ->  Datenbank-Spalte
# campaign_id  ->  id (Zahl, 'C01' -> 1) 
# product_id   ->  product_id (Zahl, 'P01' und 'P1' -> 1)
# campaign_name -> campaign_name
# start_date   ->  start_date ('01.12.2025' -> '2025-12-01')
# end_date     ->  end_date
# budget_eur   ->  budget_eur (Zahl, '25.000' -> 25000)
# target_age   ->  target_age_min + target_age_max ('18-45' -> 18, 45)
def save_campaigns_to_db(campaigns: list[SimpleNamespace], cursor: sqlite3.Cursor):
    for campaign in campaigns:
        campaign_id = normalize_id(campaign.campaign_id)
        product_id = normalize_id(campaign.product_id)

        if exists(cursor, "campaign", campaign_id):
            continue  # Duplikat (z. B. C05) oder schon aus früherem Lauf
        if not exists(cursor, "product", product_id):
            print(f"  Kampagne {campaign.campaign_id} übersprungen: Produkt {campaign.product_id} fehlt")
            continue

        age_min, age_max = split_age_range(campaign.target_age)
        cursor.execute(
            "INSERT INTO campaign (id, product_id, campaign_name, start_date, end_date, budget_eur, "
            "target_age_min, target_age_max) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (campaign_id, product_id, campaign.campaign_name.strip(),
             normalize_date(campaign.start_date), normalize_date(campaign.end_date),
             normalize_number(campaign.budget_eur), age_min, age_max),
        )
        stats["campaign"] += 1

#all fields from product in database
# CSV-Spalte   ->  Datenbank-Spalte
# product_id   ->  id (Zahl, 'P01' und 'P1' -> 1)
# product_name ->  product_name
# category     ->  category  (FK to category table)
# form      ->  form 
# ingredient_id ->  ingredient_id (FK to ingredient table)
# strength (comes from active ingredient) ->  strength
#launch_date ->  launch_date ('01.12.2025' -> '2025-12-01') 
def save_products_to_db(products: list[SimpleNamespace], cursor: sqlite3.Cursor):
    for product in products:
        product_id = normalize_id(product.product_id)
        if exists(cursor, "product", product_id):
            continue

        name, strength = split_ingredient(product.active_ingredient)
        ingredient_id = get_or_create(cursor, "ingredient", name)
        cursor.execute("UPDATE ingredient SET fda_term = ? WHERE id = ?",
                       (fda_search_term(name), ingredient_id))
        category_id = get_or_create(cursor, "product_category", product.category.strip())

        cursor.execute(
            "INSERT INTO product (id, product_name, category_id, form, ingredient_id, strength, launch_date) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (product_id, product.product_name.strip(), category_id, product.form.strip(),
             ingredient_id, strength, normalize_date(product.launch_date)),
        )
        stats["product"] += 1


# CSV-Spalte   ->  Datenbank-Spalte
# post_id      ->  id ('PO0011' -> 11)
# campaign_id  ->  campaign_id
# platform     ->  platform_id (FK platform, 'Insta'/'IG' -> 'Instagram')
# published_at ->  published_at
# impressions  ->  impressions ('86.073' -> 86073, leer -> NULL)
# likes        ->  likes
def save_posts_to_db(posts: list[SimpleNamespace], cursor: sqlite3.Cursor):
    for post in posts:
        post_id = normalize_id(post.post_id)
        campaign_id = normalize_id(post.campaign_id)

        if exists(cursor, "post", post_id):
            continue  # Duplikat (z. B. PO0011) oder schon aus früherem Lauf
        if not exists(cursor, "campaign", campaign_id):
            print(f"  Post {post.post_id} übersprungen: Kampagne {post.campaign_id} fehlt")
            continue

        platform_id = get_or_create(cursor, "platform", normalize_platform(post.platform))
        cursor.execute(
            "INSERT INTO post (id, campaign_id, platform_id, published_at, impressions, likes) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (post_id, campaign_id, platform_id, normalize_datetime(post.published_at),
             normalize_number(post.impressions), normalize_number(post.likes)),
        )
        stats["post"] += 1


# CSV-Spalte    ->  Datenbank-Spalte
# comment_id    ->  id ('CM001862' -> 1862)
# post_id       ->  post_id (Post muss existieren, sonst wird der Kommentar verworfen)
# author_handle ->  author_handle
# created_at    ->  created_at
# edited_at     ->  edited_at (leer -> NULL)
# comment_text  ->  comment_text (bereinigt)
# likes         ->  likes
def save_comments_to_db(comments: list[SimpleNamespace], cursor: sqlite3.Cursor):
    for comment in comments:
        comment_id = normalize_id(comment.comment_id)
        post_id = normalize_id(comment.post_id)

        if not exists(cursor, "post", post_id):
            print(f"  Kommentar {comment.comment_id} verworfen: Post {comment.post_id} existiert nicht")
            stats["comment verworfen (Post fehlt)"] += 1
            continue

        values = (post_id, comment.author_handle.strip(), normalize_datetime(comment.created_at),
                  normalize_datetime(comment.edited_at), clean_text(comment.comment_text),
                  normalize_number(comment.likes), comment_id)

        old = cursor.execute("SELECT edited_at FROM comment WHERE id = ?", (comment_id,)).fetchone()
        if old is None:
            cursor.execute(
                "INSERT INTO comment (post_id, author_handle, created_at, edited_at, comment_text, likes, id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", values)
            stats["comment neu"] += 1
        elif (values[3] or "") > (old[0] or ""):
            # Neuere bearbeitete Version (delivery_2): Kommentar aktualisieren und
            # alte LLM-Bewertung löschen, damit er neu klassifiziert wird
            cursor.execute(
                "UPDATE comment SET post_id = ?, author_handle = ?, created_at = ?, edited_at = ?, "
                "comment_text = ?, likes = ? WHERE id = ?", values)
            cursor.execute("DELETE FROM classification WHERE comment_id = ?", (comment_id,))
            stats["comment aktualisiert"] += 1
        # sonst: Duplikat oder ältere Version -> überspringen


# ---------------------------------------------------------------------------
# openFDA
# ---------------------------------------------------------------------------

FDA_URL = "https://api.fda.gov/drug/event.json"


#fetches the most common reported reactions for a given active ingredient from openFDA
def fetch_fda_reactions(term: str, limit: int = 10) -> list[tuple[str, int]]:
    # Fragt openFDA nach den häufigsten gemeldeten Reaktionen für einen Wirkstoff.
    # openFDA zählt selbst (count=...), wir laden keine einzelnen Meldungen herunter.
    # 'DIPHENHYDRAMINE' -> [('FATIGUE', 15729), ('NAUSEA', 13325), ...]
    params = urllib.parse.urlencode({
        "search": f'patient.drug.activesubstance.activesubstancename:"{term}"',
        "count": "patient.reaction.reactionmeddrapt.exact",
        "limit": limit,
    })
    try:
        with urllib.request.urlopen(f"{FDA_URL}?{params}", timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # openFDA meldet "keine Treffer" als 404
            print(f"  openFDA: keine Meldungen für {term}")
        else:
            print(f"  openFDA-Fehler für {term}: {e}")
        return []
    except urllib.error.URLError as e:  # z. B. kein Internet
        print(f"  openFDA nicht erreichbar ({e.reason}), wird beim nächsten Lauf erneut versucht")
        return []
    return [(row["term"], row["count"]) for row in data.get("results", [])]


def save_fda_reactions(cursor: sqlite3.Cursor, top: int = 10):
    # Für jeden Wirkstoff die Top-Nebenwirkungen speichern.
    # Hat ein Wirkstoff schon Einträge, wird openFDA nicht erneut gefragt.
    ingredients = cursor.execute("SELECT id, fda_term FROM ingredient").fetchall()
    for ingredient_id, fda_term in ingredients:
        if not fda_term:
            continue
        already = cursor.execute("SELECT 1 FROM fda_reaction WHERE ingredient_id = ?",
                                 (ingredient_id,)).fetchone()
        if already:
            continue

        reactions = fetch_fda_reactions(fda_term, limit=top)
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        for reaction, count in reactions:
            cursor.execute(
                "INSERT INTO fda_reaction (ingredient_id, reaction, report_count, fetched_at) "
                "VALUES (?, ?, ?, ?)",
                (ingredient_id, reaction, count, fetched_at),f
            )
            stats["fda_reaction"] += 1


def read_delivery(folder: str) -> dict[str, list[SimpleNamespace]]:
    data = {}
    for file_name in ["campaigns.csv", "comments.csv", "posts.csv", "products.csv"]:
        path = Path(folder) / file_name
        if path.exists():
            with open(path, encoding="utf-8-sig", newline="") as f:
                data[file_name[:-4]] = [SimpleNamespace(**row) for row in csv.DictReader(f)]
    return data

#counter for later statistics
stats = {"product": 0, "campaign": 0, "post": 0, "comment neu": 0,
         "comment aktualisiert": 0, "comment verworfen (Post fehlt)": 0, "fda_reaction": 0}


##Beispiel zur Nutzung : py main.py ..(../data/delivery_1)
def main():
    if len(sys.argv) < 2:
        print("Aufruf: py main2.py <delivery-ordner>, z. B. py main2.py ../data/delivery_1")
        return 1
    folder = sys.argv[1]
    if not Path(folder).is_dir():
        print(f"Ordner nicht gefunden: {folder}")
        return 1

    conn = sqlite3.connect(DEFAULT_DB)
    conn.execute("PRAGMA foreign_keys = ON")

    print(f"Lade {folder}")
    data = read_delivery(folder)
    cursor = conn.cursor()
    try:
        # Reihenfolge wegen Fremdschlüsseln: product -> campaign -> post -> comment
        save_products_to_db(data.get("products", []), cursor)
        save_fda_reactions(cursor)  # Schritt 3: braucht die Wirkstoffe aus den Produkten
        save_campaigns_to_db(data.get("campaigns", []), cursor)
        save_posts_to_db(data.get("posts", []), cursor)
        save_comments_to_db(data.get("comments", []), cursor)
        conn.commit()  # save all changes to the database
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print("\nErgebnis dieses Laufs:")
    for name, count in stats.items():
        print(f"  {name:<32} {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

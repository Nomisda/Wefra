"""Pipeline: lädt einen Delivery-Ordner bereinigt in die SQLite-Datenbank.

Aufruf (aus dem Ordner Solution/):
    python main.py ../data/delivery_1
    python main.py ../data/delivery_2

Schritt 1: Schema anlegen (SCHEMA unten) und Daten laden.
Schritt 2: Daten bereinigen (IDs, Datumsformate, Zahlen, Plattformen, Text,
           Duplikate, Verweise auf unbekannte Posts).

Die IDs aus der CSV werden direkt als Integer-Primärschlüssel verwendet
('P01' -> 1, 'PO0011' -> 11, 'CM001862' -> 1862). Der Lauf ist wiederholbar:
Datensätze werden per ID eingefügt oder aktualisiert, nie doppelt angelegt.
"""

from __future__ import annotations

import argparse
import csv
import html
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "case_study.db"

# Schema: wird bei jedem Lauf ausgeführt (IF NOT EXISTS), damit die Datenbank
# jederzeit aus dem Code reproduzierbar ist.

def normalize_id(id_str: str) -> int:

       # 'P01' -> 1
        #'PO0011' -> 11
       # 'CM001862' -> 1862

    match = re.search(r'\d+', id_str)
    if match:
        return int(match.group())
    else:
        raise ValueError(f"Ungültige ID: {id_str}")


def normalize_date(date_str: str) -> str:
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
            try:
                dt = datetime.strptime(date_str, fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue
        raise ValueError(f"Ungültiges Datum: {date_str}")


def normalize_number(num_str: str) -> float:
    # 25.000,00 -> 25000.0
    num_str = num_str.replace('.', '').replace(',', '.')
    try:
        return float(num_str)
    except ValueError:
        raise ValueError(f"Ungültige Zahl: {num_str}")  


def normalize_platform(platform_str: str) -> str:
    platform_str = platform_str.strip().lower()
    if platform_str in ("facebook", "fb"):
        return "Facebook"
    elif platform_str in ("instagram", "ig"):
        return "Instagram"
    elif platform_str in ("twitter", "tw"):
        return "Twitter"
    else:
        raise ValueError(f"Unbekannte Plattform: {platform_str}")

def split_age_range(age_range_str: str) -> tuple[int, int]:
    # "18-24" -> (18, 24) Ohne regulare Ausdrücke, nur splitten und int() verwenden.
    parts = age_range_str.split('-')
    if len(parts) != 2:
        raise ValueError(f"Ungültiger Altersbereich: {age_range_str}")
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        raise ValueError(f"Ungültiger Altersbereich: {age_range_str}")
 


import sqlite3
from flask import g, current_app
import config

def get_db():
    if 'db' not in g:
        conn = sqlite3.connect(config.DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db

def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def fetch_settings(school_id=1):
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings WHERE school_id = ? ORDER BY key", (school_id,)).fetchall()
    settings = {row["key"]: row["value"] for row in rows}
    school = conn.execute("SELECT name, contact_email, contact_phone, address FROM schools WHERE id = ?", (school_id,)).fetchone()
    school_name = school["name"] if school else "Maison Pakken"
    defaults = {
        "school_name": school_name,
        "school_slogan": "Excellence, discipline et accompagnement familial",
        "school_email": school["contact_email"] if school else "",
        "school_phone": school["contact_phone"] if school else "",
        "school_address": school["address"] if school else "",
        "school_year": "2025-2026",
    }
    for key, default in defaults.items():
        if not settings.get(key):
            settings[key] = default
    return settings

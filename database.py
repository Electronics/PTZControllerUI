import sqlite3

DATABASE = "./database.sqlite3"
_db = None


def _initialise(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS cameras (
            mac          TEXT PRIMARY KEY,
            name         TEXT NOT NULL,
            ip           TEXT NOT NULL,
            type         TEXT NOT NULL DEFAULT 'sony',
            autocreated  INTEGER NOT NULL DEFAULT 0,
            display_name TEXT
        )
    """)
    db.commit()


def get():
    global _db
    if _db is None:
        _db = sqlite3.connect(DATABASE)
        _db.row_factory = sqlite3.Row
        _initialise(_db)
    return _db


def close():
    global _db
    if _db is not None:
        _db.close()
        _db = None


def commit():
    get().commit()


def query(query, args=(), one=False, commit=False):
    db = get()
    cur = db.execute(query, args)
    rv = cur.fetchall()
    cur.close()
    if commit:
        db.commit()
    return (rv[0] if rv else None) if one else rv
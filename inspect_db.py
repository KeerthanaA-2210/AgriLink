
import sqlite3

db = sqlite3.connect("agrilink.db")

print("AGRILINK DATABASE INSPECTION")

tables = db.execute("""
SELECT name FROM sqlite_master
WHERE type='table'
AND name NOT LIKE 'sqlite_%'
""").fetchall()

for (table,) in tables:
    print("\nTABLE:", table)

    columns = db.execute(
        f'PRAGMA table_info("{table}")'
    ).fetchall()

    for column in columns:
        print(" -", column[1], column[2])

    count = db.execute(
        f'SELECT COUNT(*) FROM "{table}"'
    ).fetchone()[0]

    print("Total records:", count)

db.close()

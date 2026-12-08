import sqlite3, sys

path = ".cache/fastapi__fastapi.sqlite"
since = sys.argv[1] if len(sys.argv) > 1 else "2026-11-08"
con = sqlite3.connect(path)
rows = con.execute(
    "select tag, published_at from releases where published_at >= ? order by published_at", (since,)
).fetchall()
for tag, at in rows:
    print(at, tag)
print(len(rows), "releases since", since)
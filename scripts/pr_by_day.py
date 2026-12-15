import sqlite3, sys
from collections import Counter

con = sqlite3.connect(".cache/fastapi__fastapi.sqlite")
since = sys.argv[1] if len(sys.argv) > 1 else "2026-10-09"
rows = con.execute(
    "select substr(merged_at, 1, 10), is_bot from pull_requests where merged_at >= ? order by merged_at", (since,)
).fetchall()
humans, bots = Counter(), Counter()
for day, is_bot in rows:
    (bots if is_bot else humans)[day] += 1
for day in sorted(set(humans) | set(bots)):
    print(day, "people:", humans[day], "bots:", bots[day])
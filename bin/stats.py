#!/usr/bin/env python3
"""Second Brain — Memory stats dashboard"""

import sqlite3
import sys
import os
from pathlib import Path

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB", 
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

def stats():
    if not DB_PATH.exists():
        print(f"❌ Database not found at {DB_PATH}")
        sys.exit(1)
    
    conn = sqlite3.connect(str(DB_PATH))
    
    total = conn.execute("SELECT count(*) FROM memories WHERE is_deleted = 0").fetchone()[0]
    
    print("🧠 Second Brain — Memory Dashboard")
    print("═══════════════════════════════════")
    print(f"\nTotal active memories: {total}")
    
    print("\nBy Agent:")
    for row in conn.execute("SELECT agent, count(*) FROM memories WHERE is_deleted = 0 GROUP BY agent ORDER BY count(*) DESC"):
        print(f"  {row[0]}: {row[1]}")
    
    print("\nBy Type:")
    for row in conn.execute("SELECT type, count(*) FROM memories WHERE is_deleted = 0 GROUP BY type ORDER BY count(*) DESC"):
        print(f"  {row[0]}: {row[1]}")
    
    print("\nBy Durability:")
    for row in conn.execute("SELECT durability, count(*) FROM memories WHERE is_deleted = 0 GROUP BY durability"):
        print(f"  {row[0]}: {row[1]}")
    
    avg = conn.execute("SELECT ROUND(AVG(confidence),2), ROUND(AVG(importance),2) FROM memories WHERE is_deleted = 0").fetchone()
    print(f"\nAverage scores: confidence={avg[0]}, importance={avg[1]}")
    
    print("\nMost accessed:")
    for row in conn.execute("SELECT access_count, content FROM memories WHERE is_deleted = 0 ORDER BY access_count DESC LIMIT 5"):
        content = row[1][:60] + "..." if len(row[1]) > 60 else row[1]
        print(f"  [{row[0]}x] {content}")
    
    print("\nHighest importance:")
    for row in conn.execute("SELECT ROUND(importance,1), content FROM memories WHERE is_deleted = 0 ORDER BY importance DESC LIMIT 5"):
        content = row[1][:60] + "..." if len(row[1]) > 60 else row[1]
        print(f"  [imp={row[0]}] {content}")
    
    consol = conn.execute("SELECT count(*) FROM consolidations WHERE is_active = 1").fetchone()[0]
    deleted = conn.execute("SELECT count(*) FROM memories WHERE is_deleted = 1").fetchone()[0]
    print(f"\nActive consolidations: {consol}")
    print(f"Soft-deleted: {deleted}")
    
    db_size = DB_PATH.stat().st_size
    if db_size > 1048576:
        print(f"Database size: {db_size/1048576:.1f} MB")
    else:
        print(f"Database size: {db_size/1024:.1f} KB")
    
    conn.close()

if __name__ == "__main__":
    stats()
#!/usr/bin/env python3
"""Second Brain — Add a memory (SQL-safe via Python sqlite3)"""

import sqlite3
import sys
import json
import time
import os
from pathlib import Path

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB", 
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

DURABILITY_DAYS = {"ephemeral": 7, "medium": 30, "durable": 365}

def add_memory(agent, mtype, content, subject="", confidence=0.5, 
               importance=0.5, durability="medium", source_session=""):
    if not DB_PATH.exists():
        print(f"❌ Database not found at {DB_PATH}")
        sys.exit(1)
    
    conn = sqlite3.connect(str(DB_PATH))
    now = time.time()
    expires = now + DURABILITY_DAYS.get(durability, 30) * 86400
    
    try:
        conn.execute("""
            INSERT INTO memories (agent, type, content, subject, confidence, 
                                 importance, durability, source_session, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(agent, type, content) DO UPDATE SET
                confidence = MAX(confidence, excluded.confidence),
                importance = MAX(importance, excluded.importance),
                last_accessed = strftime('%s','now'),
                access_count = access_count + 1,
                expires_at = CASE 
                    WHEN excluded.confidence > confidence OR excluded.importance > importance
                    THEN excluded.expires_at ELSE expires_at END
        """, (agent, mtype, content, subject, confidence, importance, 
              durability, source_session, expires))
        conn.commit()
        print(f"✅ Memory stored: [{mtype}] {content}")
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    finally:
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--json":
        data = json.load(sys.stdin)
        add_memory(
            agent=data["agent"],
            mtype=data["type"],
            content=data["content"],
            subject=data.get("subject", ""),
            confidence=data.get("confidence", 0.5),
            importance=data.get("importance", 0.5),
            durability=data.get("durability", "medium"),
            source_session=data.get("source_session", ""),
        )
    elif len(sys.argv) >= 4:
        add_memory(
            agent=sys.argv[1],
            mtype=sys.argv[2],
            content=sys.argv[3],
            subject=sys.argv[4] if len(sys.argv) > 4 else "",
            confidence=float(sys.argv[5]) if len(sys.argv) > 5 else 0.5,
            importance=float(sys.argv[6]) if len(sys.argv) > 6 else 0.5,
            durability=sys.argv[7] if len(sys.argv) > 7 else "medium",
            source_session=sys.argv[8] if len(sys.argv) > 8 else "",
        )
    else:
        print("Usage: add-memory.py <agent> <type> <content> [subject] [confidence] [importance] [durability]")
        print("   or: echo '{...json...}' | add-memory.py --json")
        sys.exit(1)
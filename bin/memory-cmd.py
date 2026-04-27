#!/usr/bin/env python3
"""Second Brain — Slash Command Handler

Handles /memory commands from OpenClaw agents:
  /memory              — show memory dashboard
  /memory search QUERY — search memories
  /memory remember TEXT — manually add a memory (importance 1.0, durable)
  /memory forget TEXT   — soft-delete matching memories
  /memory consolidate  — run consolidation now
  /memory prune        — run pruning now
  /memory stats        — detailed statistics

Usage: python3 memory-cmd.py <agent> <command> [args...]
       echo "/memory search spending" | python3 memory-cmd.py myagent
"""

import sqlite3
import sys
import json
import time
import os
from pathlib import Path

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

def cmd_stats(agent="%"):
    """Show memory dashboard."""
    if not DB_PATH.exists():
        return "❌ Database not found"

    conn = sqlite3.connect(str(DB_PATH))
    
    total = conn.execute("SELECT COUNT(*) FROM memories WHERE is_deleted = 0 AND agent LIKE ?", (agent,)).fetchone()[0]
    
    by_type = conn.execute("""
        SELECT type, COUNT(*) FROM memories 
        WHERE is_deleted = 0 AND agent LIKE ?
        GROUP BY type ORDER BY COUNT(*) DESC
    """, (agent,)).fetchall()
    
    by_durability = conn.execute("""
        SELECT durability, COUNT(*) FROM memories 
        WHERE is_deleted = 0 AND agent LIKE ?
        GROUP BY durability
    """, (agent,)).fetchall()
    
    avg_scores = conn.execute("""
        SELECT ROUND(AVG(confidence), 2), ROUND(AVG(importance), 2)
        FROM memories WHERE is_deleted = 0 AND agent LIKE ?
    """, (agent,)).fetchone()
    
    top_accessed = conn.execute("""
        SELECT content, access_count FROM memories 
        WHERE is_deleted = 0 AND agent LIKE ?
        ORDER BY access_count DESC LIMIT 5
    """, (agent,)).fetchall()
    
    top_important = conn.execute("""
        SELECT content, importance FROM memories 
        WHERE is_deleted = 0 AND agent LIKE ?
        ORDER BY importance DESC LIMIT 5
    """, (agent,)).fetchall()
    
    consolidations = conn.execute("""
        SELECT COUNT(*) FROM consolidations WHERE is_active = 1 AND agent LIKE ?
    """, (agent,)).fetchone()[0]
    
    soft_deleted = conn.execute("SELECT COUNT(*) FROM memories WHERE is_deleted = 1").fetchone()[0]
    
    conn.close()
    
    lines = [
        f"🧠 Second Brain — Memory Dashboard",
        f"═══════════════════════════════════",
        f"",
        f"Total active memories: {total}",
        f"",
        f"By Type:",
    ]
    for mtype, count in by_type:
        lines.append(f"  {mtype}: {count}")
    
    lines.append(f"\nBy Durability:")
    for dur, count in by_durability:
        lines.append(f"  {dur}: {count}")
    
    lines.append(f"\nAverage scores: confidence={avg_scores[0]}, importance={avg_scores[1]}")
    
    lines.append(f"\nMost accessed:")
    for content, count in top_accessed:
        lines.append(f"  [{count}x] {content[:60]}...")
    
    lines.append(f"\nHighest importance:")
    for content, imp in top_important:
        lines.append(f"  [imp={imp}] {content[:60]}...")
    
    lines.append(f"\nActive consolidations: {consolidations}")
    lines.append(f"Soft-deleted: {soft_deleted}")
    
    # DB size
    db_size = DB_PATH.stat().st_size / 1024
    lines.append(f"Database size: {db_size:.1f} KB")
    
    return "\n".join(lines)


def cmd_search(query, agent="%", max_results=5):
    """Search memories by keyword."""
    if not DB_PATH.exists():
        return "❌ Database not found"
    
    # Import and use recall.py logic
    sys.path.insert(0, str(Path(__file__).parent))
    from recall import recall
    
    # Capture recall output
    import io
    old_stdout = sys.stdout
    sys.stdout = io.StringIO()
    try:
        recall(query, agent=agent, max_results=max_results, max_chars=1500)
        output = sys.stdout.getvalue()
    finally:
        sys.stdout = old_stdout
    
    if not output or output.strip() == "No relevant memories found.":
        return f"🔍 No memories found matching '{query}'"
    
    return f"🔍 Search results for '{query}':\n\n{output}"


def cmd_remember(agent, text, mtype="episode", subject="", confidence=0.95, importance=1.0, durability="durable"):
    """Manually add a memory with high importance (bookmarked)."""
    if not DB_PATH.exists():
        return "❌ Database not found"
    
    conn = sqlite3.connect(str(DB_PATH))
    now = time.time()
    durability_days = {"ephemeral": 7, "medium": 30, "durable": 365}
    expires = now + durability_days.get(durability, 365) * 86400
    
    try:
        conn.execute("""
            INSERT INTO memories (agent, type, content, subject, confidence, importance, durability, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(agent, type, content) DO UPDATE SET
                confidence = MAX(confidence, excluded.confidence),
                importance = MAX(importance, excluded.importance),
                last_accessed = strftime('%s','now'),
                access_count = access_count + 1
        """, (agent, mtype, text, subject or "", float(confidence), float(importance), durability, expires))
        conn.commit()
        conn.close()
        return f"📌 Remembered: [{mtype}] {text}\n   importance={importance}, durability={durability}"
    except Exception as e:
        conn.close()
        return f"❌ Failed to remember: {e}"


def cmd_forget(agent, text):
    """Soft-delete memories matching text."""
    if not DB_PATH.exists():
        return "❌ Database not found"
    
    conn = sqlite3.connect(str(DB_PATH))
    
    # Find matching memories
    matches = conn.execute("""
        SELECT id, type, content, importance FROM memories
        WHERE agent LIKE ? AND content LIKE ? AND is_deleted = 0
    """, (agent, f"%{text}%")).fetchall()
    
    if not matches:
        conn.close()
        return f"🔍 No memories found matching '{text}'"
    
    # Protect important memories
    protected = [m for m in matches if m[3] >= 0.8]
    deletable = [m for m in matches if m[3] < 0.8]
    
    if not deletable and protected:
        conn.close()
        return f"🛡️ Found {len(protected)} matching memories, but all have importance ≥0.8 (protected).\nUse more specific text to narrow down."
    
    # Soft-delete
    for m in deletable:
        conn.execute("UPDATE memories SET is_deleted = 1 WHERE id = ?", (m[0],))
    
    conn.commit()
    conn.close()
    
    result = f"🗑️ Forgot {len(deletable)} memories:"
    for m in deletable[:5]:
        result += f"\n  [{m[1]}] {m[2][:60]}..."
    if protected:
        result += f"\n🛡️ {len(protected)} protected memories kept"
    return result


def cmd_consolidate(agent):
    """Run consolidation."""
    import subprocess
    result = subprocess.run(
        [sys.executable, str(Path(__file__).parent / "consolidate.py"), agent, "--force"],
        capture_output=True, text=True, timeout=180
    )
    return result.stdout if result.stdout else result.stderr


def cmd_prune(dry_run=False):
    """Run pruning."""
    import subprocess
    args = [sys.executable, str(Path(__file__).parent / "prune.py")]
    if dry_run:
        args.append("--dry-run")
    result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    return result.stdout if result.stdout else result.stderr


def cmd_help():
    """Show available commands."""
    return """🧠 Second Brain Commands:

/memory              — Show memory dashboard
/memory search QUERY — Search memories
/memory remember TEXT — Bookmark a memory (importance=1.0, durable)
/memory remember TYPE|TEXT — Remember with type (e.g. "preference|Loves pizza")
/memory forget TEXT  — Soft-delete matching memories
/memory consolidate  — Run consolidation now
/memory prune        — Run pruning now
/memory stats        — Detailed statistics
/memory help         — Show this help

Types: identity, preference, goal, project, habit, decision, constraint, relationship, episode, reflection

Sentiment tags: positive, negative, neutral (stored in subject field as tag)
Example: /memory remember episode|Got promoted at work positive
Or: /memory remember constraint|Zero spend rule negative"""


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(cmd_help())
        sys.exit(0)
    
    agent = sys.argv[1]
    command = sys.argv[2].lower()
    args = sys.argv[3:] if len(sys.argv) > 3 else []
    
    if command == "" or command == "stats" or command == "dashboard":
        print(cmd_stats(agent))
    elif command == "search":
        query = " ".join(args) if args else ""
        if not query:
            print("Usage: /memory search QUERY")
            sys.exit(1)
        print(cmd_search(query, agent))
    elif command == "remember":
        text = " ".join(args) if args else ""
        if not text:
            print("Usage: /memory remember TEXT")
            sys.exit(1)
        # Support TYPE|TEXT|SENTIMENT format
        # e.g. "episode|Got promoted|positive" or "preference|Loves pizza"
        parts = text.split("|", 2)
        sentiment = ""
        if len(parts) == 3:
            mtype = parts[0].strip().lower()
            content = parts[1].strip()
            sentiment = parts[2].strip().lower()
        elif len(parts) == 2:
            mtype = parts[0].strip().lower()
            content = parts[1].strip()
        else:
            mtype = "episode"
            content = text
        # Store sentiment in subject field as tag
        subject = f"sentiment:{sentiment}" if sentiment else ""
        print(cmd_remember(agent, content, mtype=mtype, subject=subject))
    elif command == "forget":
        text = " ".join(args) if args else ""
        if not text:
            print("Usage: /memory forget TEXT")
            sys.exit(1)
        print(cmd_forget(agent, text))
    elif command == "consolidate":
        print(cmd_consolidate(agent))
    elif command == "prune":
        print(cmd_prune())
    elif command == "help":
        print(cmd_help())
    else:
        print(f"Unknown command: {command}")
        print(cmd_help())
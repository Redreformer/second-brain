#!/usr/bin/env python3
"""Second Brain — Cross-Agent Memory Sharing (Phase 7)

Enables agents to read memories from other agents in the fleet.
Each agent owns their memories but can query others for shared context.

Usage:
  python3 share.py --list                          # list all agents with memories
  python3 share.py --search myagent "Liverpool"      # search another agent's memories
  python3 share.py --recall assistant "spending rule"  # recall from another agent
  python3 share.py --export myagent                  # export an agent's memories as JSON
  python3 share.py --export-all                     # export all memories as JSON
  python3 share.py --merge-duplicates myagent         # find and merge near-duplicates
  python3 share.py --dedup myagent --dry-run          # preview duplicate merges

The recall-hook.py already supports cross-agent recall by default (agent="%"),
but this tool gives explicit control over sharing.
"""

import sqlite3
import sys
import json
import time
import os
import difflib
from pathlib import Path
from collections import defaultdict

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

EXPORT_DIR = Path.home() / ".openclaw" / "memory" / "exports"


def list_agents():
    """List all agents with memories in the database."""
    if not DB_PATH.exists():
        print("❌ Database not found")
        return

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT agent, COUNT(*) as count,
               ROUND(AVG(confidence), 2) as avg_conf,
               ROUND(AVG(importance), 2) as avg_imp
        FROM memories
        WHERE is_deleted = 0
        GROUP BY agent
        ORDER BY count DESC
    """).fetchall()

    conn.close()

    if not rows:
        print("No agents found in database.")
        return

    print("🧠 Agents with memories:")
    print()
    for r in rows:
        print(f"  {r['agent']:12s}  {r['count']:3d} memories  conf={r['avg_conf']}  imp={r['avg_imp']}")


def search_agent(agent, query, max_results=5):
    """Search another agent's memories."""
    if not DB_PATH.exists():
        print("❌ Database not found")
        return

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    now = time.time()

    # FTS5 search
    keywords = [f'"{w}"' for w in query.split() if len(w) > 2]
    if not keywords:
        print("Query too short. Use at least one word with 3+ characters.")
        conn.close()
        return

    fts_query = " OR ".join(keywords)

    try:
        rows = conn.execute("""
            SELECT m.id, m.type, m.content, m.subject, m.confidence, m.importance,
                   m.durability, m.created_at, f.rank
            FROM memories m
            JOIN memories_fts f ON f.rowid = m.id
            WHERE memories_fts MATCH ?
              AND m.agent = ?
              AND m.is_deleted = 0
              AND (m.expires_at IS NULL OR m.expires_at > ?)
            ORDER BY f.rank
            LIMIT ?
        """, (fts_query, agent, now, max_results)).fetchall()
    except sqlite3.OperationalError as e:
        print(f"❌ Search error: {e}")
        conn.close()
        return

    conn.close()

    if not rows:
        print(f"🔍 No memories found for agent '{agent}' matching '{query}'")
        return

    print(f"🔍 Memories from {agent} matching '{query}':")
    print()
    for r in rows:
        age_days = (now - r['created_at']) / 86400
        print(f"  [{r['type']}] {r['content']}")
        print(f"    conf={r['confidence']} imp={r['importance']} age={age_days:.0f}d")


def export_memories(agent=None, format="json"):
    """Export memories to JSON or Markdown."""
    if not DB_PATH.exists():
        print("❌ Database not found")
        return

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    if agent:
        rows = conn.execute("""
            SELECT * FROM memories WHERE agent = ? AND is_deleted = 0 ORDER BY importance DESC
        """, (agent,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT * FROM memories WHERE is_deleted = 0 ORDER BY agent, importance DESC
        """).fetchall()

    conn.close()

    if not rows:
        print(f"No memories found for agent '{agent}'")
        return

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{agent}_memories_{timestamp}" if agent else f"all_memories_{timestamp}"

    if format == "json":
        filepath = EXPORT_DIR / f"{filename}.json"
        data = []
        for r in rows:
            data.append({k: r[k] for k in r.keys()})
        filepath.write_text(json.dumps(data, indent=2, default=str))
        print(f"✅ Exported {len(data)} memories to {filepath}")

    elif format == "markdown":
        filepath = EXPORT_DIR / f"{filename}.md"
        lines = [f"# Memory Export: {agent or 'All Agents'}", f"Exported: {time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
        
        current_agent = None
        for r in rows:
            if r['agent'] != current_agent:
                current_agent = r['agent']
                lines.append(f"## {current_agent}")
                lines.append("")
            lines.append(f"- [{r['type']}] {r['content']}")
            lines.append(f"  conf={r['confidence']} imp={r['importance']} dur={r['durability']}")
        
        lines.append("")
        filepath.write_text("\n".join(lines))
        print(f"✅ Exported {len(rows)} memories to {filepath}")


def find_duplicates(agent="%", threshold=0.75, dry_run=True):
    """Find and merge near-duplicate memories using text similarity."""
    if not DB_PATH.exists():
        print("❌ Database not found")
        return

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT id, agent, type, content, subject, confidence, importance, durability
        FROM memories
        WHERE is_deleted = 0 AND agent LIKE ?
        ORDER BY agent, type, content
    """, (agent,)).fetchall()

    conn.close()

    if len(rows) < 2:
        print("Not enough memories to check for duplicates.")
        return

    # Compare all pairs for similarity
    duplicates = []
    checked = set()

    for i, r1 in enumerate(rows):
        for j, r2 in enumerate(rows):
            if j <= i:
                continue
            if r1['agent'] != r2['agent']:
                continue

            pair_key = (min(r1['id'], r2['id']), max(r1['id'], r2['id']))
            if pair_key in checked:
                continue
            checked.add(pair_key)

            # Same type + similar content = potential duplicate
            similarity = difflib.SequenceMatcher(None, r1['content'].lower(), r2['content'].lower()).ratio()
            if similarity >= threshold:
                duplicates.append((r1, r2, similarity))

    if not duplicates:
        print("✅ No near-duplicates found!")
        return

    print(f"🔍 Found {len(duplicates)} potential duplicate pair(s):")
    print()

    merged = 0
    for r1, r2, sim in sorted(duplicates, key=lambda x: x[2], reverse=True):
        print(f"  Similarity: {sim:.2f}")
        print(f"  [{r1['type']}] id={r1['id']} conf={r1['confidence']} imp={r1['importance']}: {r1['content'][:80]}")
        print(f"  [{r2['type']}] id={r2['id']} conf={r2['confidence']} imp={r2['importance']}: {r2['content'][:80]}")

        # Determine which to keep (higher importance, or higher confidence, or newer)
        keep = r1 if (r1['importance'], r1['confidence']) >= (r2['importance'], r2['confidence']) else r2
        remove = r2 if keep['id'] == r1['id'] else r1

        print(f"  → Keep id={keep['id']}, remove id={remove['id']}")

        if not dry_run:
            conn2 = sqlite3.connect(str(DB_PATH))
            # Boost the kept memory's confidence and importance
            new_conf = max(keep['confidence'], remove['confidence'])
            new_imp = max(keep['importance'], remove['importance'])
            conn2.execute("""
                UPDATE memories SET confidence = ?, importance = ?,
                                    last_accessed = strftime('%s','now'),
                                    access_count = access_count + 1
                WHERE id = ?
            """, (new_conf, new_imp, keep['id']))
            # Soft-delete the duplicate
            conn2.execute("UPDATE memories SET is_deleted = 1 WHERE id = ?", (remove['id'],))
            conn2.commit()
            conn2.close()
            merged += 1
            print(f"  ✅ Merged (kept {keep['id']}, deleted {remove['id']})")
        print()

    if dry_run:
        print(f"(DRY RUN — {len(duplicates)} pairs found. Run without --dry-run to merge.)")
    else:
        print(f"✅ Merged {merged} duplicate pairs.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Second Brain — Cross-Agent Sharing & Utilities")
    parser.add_argument("--list", action="store_true", help="List all agents with memories")
    parser.add_argument("--search", nargs=2, metavar=("AGENT", "QUERY"), help="Search another agent's memories")
    parser.add_argument("--recall", nargs=2, metavar=("AGENT", "QUERY"), help="Recall from another agent")
    parser.add_argument("--export", metavar="AGENT", help="Export an agent's memories as JSON")
    parser.add_argument("--export-all", action="store_true", help="Export all memories as JSON")
    parser.add_argument("--export-md", metavar="AGENT", help="Export as Markdown")
    parser.add_argument("--merge-duplicates", metavar="AGENT", help="Find and merge near-duplicates for an agent")
    parser.add_argument("--dedup", metavar="AGENT", help="Find near-duplicates (dry-run)")
    parser.add_argument("--threshold", type=float, default=0.75, help="Similarity threshold for dedup (0-1, default: 0.75)")

    args = parser.parse_args()

    if args.list:
        list_agents()
    elif args.search:
        search_agent(args.search[0], args.search[1])
    elif args.recall:
        search_agent(args.recall[0], args.recall[1])
    elif args.export:
        export_memories(args.export, format="json")
    elif args.export_all:
        export_memories(format="json")
    elif args.export_md:
        export_memories(args.export_md, format="markdown")
    elif args.merge_duplicates:
        find_duplicates(agent=args.merge_duplicates, threshold=args.threshold, dry_run=False)
    elif args.dedup:
        find_duplicates(agent=args.dedup, threshold=args.threshold, dry_run=True)
    else:
        parser.print_help()
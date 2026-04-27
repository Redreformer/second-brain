#!/usr/bin/env python3
"""Second Brain — Recall relevant memories (FTS5 + composite scoring)

Phase 3: Pre-response memory retrieval with composite ranking.
Usage: recall.py <query> [agent] [max_results] [max_chars]
       recall.py --context <query> [agent]   # formatted for OpenClaw context injection
"""

import sqlite3
import sys
import json
import math
import time
import os
from pathlib import Path

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

# Composite score weights (from config)
W_RELEVANCE = 0.4
W_IMPORTANCE = 0.3
W_RECENCY = 0.2
W_FREQUENCY = 0.1

# Recency: exponential decay half-life in seconds (7 days)
RECENCY_HALFLIFE = 7 * 86400  # 604800
RECENCY_LAMBDA = math.log(2) / RECENCY_HALFLIFE  # ~1.15e-6


def recall(query, agent="%", max_results=5, max_chars=900, context_format=False):
    if not DB_PATH.exists():
        print("❌ Database not found at", DB_PATH)
        sys.exit(1)

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    now = time.time()

    # FTS5 search — use OR terms for broader recall
    # Handle multi-word queries by joining with OR
    fts_query = " OR ".join(f'"{w}"' for w in query.split() if len(w) > 2)
    if not fts_query:
        fts_query = f'"{query}"'

    try:
        rows = conn.execute("""
            SELECT m.id, m.agent, m.type, m.content, m.subject,
                   m.confidence, m.importance, m.durability,
                   m.last_accessed, m.access_count,
                   f.rank AS fts_rank
            FROM memories m
            JOIN memories_fts f ON f.rowid = m.id
            WHERE memories_fts MATCH ?
              AND m.agent LIKE ?
              AND m.is_deleted = 0
              AND (m.expires_at IS NULL OR m.expires_at > ?)
        """, (fts_query, agent, now)).fetchall()
    except sqlite3.OperationalError as e:
        # FTS5 syntax error — fall back to simple token search
        simple_query = query.replace("'", "").replace('"', "")
        try:
            rows = conn.execute("""
                SELECT m.id, m.agent, m.type, m.content, m.subject,
                       m.confidence, m.importance, m.durability,
                       m.last_accessed, m.access_count,
                       f.rank AS fts_rank
                FROM memories m
                JOIN memories_fts f ON f.rowid = m.id
                WHERE memories_fts MATCH ?
                  AND m.agent LIKE ?
                  AND m.is_deleted = 0
            """, (simple_query, agent)).fetchall()
        except sqlite3.OperationalError:
            print("No relevant memories found.")
            conn.close()
            return

    if not rows:
        print("No relevant memories found.")
        conn.close()
        return

    # Score each result with proper composite formula
    scored = []
    for r in rows:
        # FTS relevance: rank is negative (closer to 0 = better)
        # Normalize: abs(rank) gives distance; invert and cap at 1.0
        # A rank of -1 → relevance ~1.0, rank of -100 → relevance ~0.01
        if r['fts_rank'] is not None:
            fts_relevance = min(1.0, 1.0 / (1.0 + abs(r['fts_rank'])))
        else:
            fts_relevance = 0.0

        importance = r['importance'] if r['importance'] else 0.5

        # Recency: exponential decay from last_accessed
        # If never accessed (last_accessed = created_at), use created_at
        last_acc = r['last_accessed'] if r['last_accessed'] else r['id']
        age_seconds = now - last_acc
        recency = math.exp(-RECENCY_LAMBDA * age_seconds)

        # Frequency: log-scaled access count
        acc = r['access_count'] if r['access_count'] else 0
        frequency = min(1.0, math.log(acc + 1) / math.log(20))

        # Confidence boost: higher confidence memories get a small bonus
        conf = r['confidence'] if r['confidence'] else 0.5

        composite = (fts_relevance * W_RELEVANCE +
                    importance * W_IMPORTANCE +
                    recency * W_RECENCY +
                    frequency * W_FREQUENCY)

        # Small confidence tiebreaker (max 5% swing)
        composite *= (0.95 + 0.1 * conf)

        scored.append((composite, r))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Format output within char budget
    output_lines = []
    total_chars = 0
    recalled_ids = []

    for score, r in scored[:max_results]:
        if context_format:
            line = f"• [{r['type']}] {r['content']} (score:{score:.2f})"
        else:
            line = f"[{r['agent']}/{r['type']}] {r['content']} (score: {score:.2f})"

        if total_chars + len(line) + 1 > max_chars:
            break

        output_lines.append(line)
        total_chars += len(line) + 1
        recalled_ids.append(r['id'])

    # Update access stats for recalled memories
    if recalled_ids:
        placeholders = ",".join("?" * len(recalled_ids))
        conn.execute(f"""
            UPDATE memories
            SET last_accessed = strftime('%s','now'),
                access_count = access_count + 1
            WHERE id IN ({placeholders})
        """, recalled_ids)

    conn.commit()
    conn.close()

    # Output
    if context_format:
        if output_lines:
            print("🧠 Relevant memories:")
            for line in output_lines:
                print(line)
        else:
            print()  # no memories = empty context block
    else:
        print("\n".join(output_lines))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  recall.py <query> [agent] [max_results] [max_chars]")
        print("  recall.py --context <query> [agent]   # OpenClaw context format")
        sys.exit(1)

    if sys.argv[1] == "--context":
        query = sys.argv[2] if len(sys.argv) > 2 else ""
        agent = sys.argv[3] if len(sys.argv) > 3 else "%"
        recall(query, agent=agent, max_results=5, max_chars=900, context_format=True)
    else:
        recall(
            query=sys.argv[1],
            agent=sys.argv[2] if len(sys.argv) > 2 else "%",
            max_results=int(sys.argv[3]) if len(sys.argv) > 3 else 5,
            max_chars=int(sys.argv[4]) if len(sys.argv) > 4 else 900,
        )
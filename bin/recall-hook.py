#!/usr/bin/env python3
"""Second Brain — OpenClaw Recall Hook (Phase 3)

Called before each agent response to inject relevant memories into context.
This is the bridge between the second-brain database and OpenClaw's agent loop.

Usage:
  python3 recall-hook.py <agent> <current_message>

Output: Formatted memory context block (or empty if no relevant memories)
Intended to be injected as context before the agent formulates a response.

Integration modes:
  1. SKILL.md pre-response instruction — agent calls this before replying
  2. Wrapper script — pipes output into agent's context
  3. Heartbeat recall — bulk recall during periodic checks
"""

import sqlite3
import sys
import json
import math
import time
import os
import re
from pathlib import Path

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))

# Weights
W_RELEVANCE = 0.4
W_IMPORTANCE = 0.3
W_RECENCY = 0.2
W_FREQUENCY = 0.1
RECENCY_HALFLIFE = 7 * 86400
RECENCY_LAMBDA = math.log(2) / RECENCY_HALFLIFE

# Budget
MAX_MEMORIES = 5
MAX_CHARS = 900

# Stop words to skip in keyword extraction
STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "must", "shall", "can", "need", "dare",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "through", "during", "before", "after", "above", "below",
    "between", "out", "off", "over", "under", "again", "further", "then",
    "once", "and", "but", "or", "nor", "not", "so", "yet", "both",
    "either", "neither", "each", "every", "all", "any", "few", "more",
    "most", "other", "some", "such", "no", "only", "own", "same", "than",
    "too", "very", "just", "because", "if", "when", "where", "how",
    "what", "which", "who", "whom", "this", "that", "these", "those",
    "i", "me", "my", "myself", "we", "our", "ours", "you", "your",
    "he", "him", "his", "she", "her", "it", "its", "they", "them",
    "their", "here", "there", "about", "up", "also", "much", "well",
    "please", "thanks", "thank", "hello", "hey", "hi", "ok", "okay",
}


def extract_keywords(text, max_keywords=8):
    """Extract search-worthy keywords from a message."""
    # Lowercase and strip punctuation
    words = re.findall(r'[a-zA-Z0-9]+', text.lower())
    # Remove stop words and very short words
    keywords = [w for w in words if w not in STOP_WORDS and len(w) > 2]
    # Deduplicate preserving order
    seen = set()
    unique = []
    for w in keywords:
        if w not in seen:
            seen.add(w)
            unique.append(w)
    return unique[:max_keywords]


def build_fts_query(keywords):
    """Build an FTS5 query from keywords using OR for broad recall."""
    if not keywords:
        return None
    return " OR ".join(f'"{kw}"' for kw in keywords)


def recall_for_context(agent, message_text):
    """Main recall function — returns formatted context string."""
    if not DB_PATH.exists():
        return ""

    keywords = extract_keywords(message_text)
    if not keywords:
        return ""

    fts_query = build_fts_query(keywords)
    if not fts_query:
        return ""

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    now = time.time()

    try:
        rows = conn.execute("""
            SELECT m.id, m.agent, m.type, m.content, m.subject,
                   m.confidence, m.importance, m.durability,
                   m.last_accessed, m.access_count,
                   f.rank AS fts_rank
            FROM memories m
            JOIN memories_fts f ON f.rowid = m.id
            WHERE memories_fts MATCH ?
              AND m.is_deleted = 0
              AND (m.expires_at IS NULL OR m.expires_at > ?)
        """, (fts_query, now)).fetchall()
    except sqlite3.OperationalError:
        conn.close()
        return ""

    if not rows:
        conn.close()
        return ""

    # Score with composite formula
    scored = []
    for r in rows:
        if r['fts_rank'] is not None:
            fts_relevance = min(1.0, 1.0 / (1.0 + abs(r['fts_rank'])))
        else:
            fts_relevance = 0.0

        importance = r['importance'] if r['importance'] else 0.5
        last_acc = r['last_accessed'] if r['last_accessed'] else 0
        age_seconds = now - last_acc if last_acc > 0 else 999999
        recency = math.exp(-RECENCY_LAMBDA * age_seconds)
        acc = r['access_count'] if r['access_count'] else 0
        frequency = min(1.0, math.log(acc + 1) / math.log(20))
        conf = r['confidence'] if r['confidence'] else 0.5

        composite = (fts_relevance * W_RELEVANCE +
                    importance * W_IMPORTANCE +
                    recency * W_RECENCY +
                    frequency * W_FREQUENCY)
        composite *= (0.95 + 0.1 * conf)

        scored.append((composite, r))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Build output within budget
    output_lines = []
    total_chars = 0
    recalled_ids = []

    for score, r in scored[:MAX_MEMORIES]:
        # Skip very low scores (unlikely to be relevant)
        if score < 0.15:
            break

        line = f"• [{r['type']}] {r['content']}"
        if total_chars + len(line) + 1 > MAX_CHARS:
            break

        output_lines.append(line)
        total_chars += len(line) + 1
        recalled_ids.append(r['id'])

    # Update access stats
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

    if output_lines:
        header = "🧠 Recalled memories:"
        return header + "\n" + "\n".join(output_lines)
    return ""


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: recall-hook.py <agent> <current_message>")
        print("  agent: any agent name you've configured")
        print("  message: the user's current message text")
        print()
        print("Output: formatted memory context block (or empty)")
        print()
        print("Example:")
        print('  recall-hook.py myagent "Can you check my calendar for tomorrow?"')
        print()
        print("Integration: Add to SKILL.md as a pre-response step")
        sys.exit(1)

    agent = sys.argv[1]
    message = " ".join(sys.argv[2:])  # allow multi-word messages

    result = recall_for_context(agent, message)
    if result:
        print(result)
    # If no memories found, output nothing (agent proceeds without context)
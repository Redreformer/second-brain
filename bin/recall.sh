#!/bin/bash
# Second Brain — Recall relevant memories
# Usage: recall.sh <query> [agent] [max_results] [max_chars]
# Returns formatted memory context for injection into agent context

set -euo pipefail

DB_PATH="${SECOND_BRAIN_DB:-$HOME/.openclaw/memory/second-brain.db}"
QUERY="${1:?Usage: recall.sh <query> [agent] [max_results] [max_chars]}"
AGENT="${2:-%}"       # % = all agents (SQL wildcard)
MAX_RESULTS="${3:-5}"
MAX_CHARS="${4:-900}"

# Escape single quotes for SQL
QUERY_ESCAPED=$(echo "$QUERY" | sed "s/'/''/g")

# Composite scoring: relevance(0.4) + importance(0.3) + recency(0.2) + frequency(0.1)
# Recency: exponential decay, half-life = 7 days (604800s)
# Frequency: log-scaled access count
sqlite3 -json "$DB_PATH" "
WITH ranked AS (
    SELECT
        m.id,
        m.agent,
        m.type,
        m.content,
        m.subject,
        m.confidence,
        m.importance,
        m.durability,
        m.last_accessed,
        m.access_count,
        f.rank AS fts_rank,
        -- Relevance: normalize FTS rank (negative, closer to 0 = better)
        MIN(1.0, ABS(f.rank) / 10.0) AS relevance_norm,
        -- Importance: already 0-1
        m.importance AS importance_norm,
        -- Recency: exponential decay (half-life 7 days)
        (m.importance * 0.3 + 0.1) * EXP(-0.0000001 * (strftime('%s','now') - m.last_accessed)) AS recency_norm,
        -- Frequency: log-scaled
        MIN(1.0, LN(m.access_count + 1) / LN(20)) AS frequency_norm,
        -- Composite score
        (MIN(1.0, ABS(f.rank) / 10.0) * 0.4 +
         m.importance * 0.3 +
         (m.importance * 0.3 + 0.1) * EXP(-0.0000001 * (strftime('%s','now') - m.last_accessed)) * 0.2 +
         MIN(1.0, LN(m.access_count + 1) / LN(20)) * 0.1
        ) AS composite_score
    FROM memories m
    JOIN memories_fts f ON f.rowid = m.id
    WHERE memories_fts MATCH '\"$QUERY_ESCAPED\"'
      AND m.agent LIKE '$AGENT'
      AND m.is_deleted = 0
      AND (m.expires_at IS NULL OR m.expires_at > strftime('%s','now'))
)
SELECT agent, type, content, subject, confidence, importance, composite_score
FROM ranked
ORDER BY composite_score DESC
LIMIT $MAX_RESULTS;
" 2>/dev/null | jq -r '.[] | "[\(.agent)/\(.type)] \(.content) (score: \(.composite_score | . * 100 | round / 100))"' 2>/dev/null | head -c "$MAX_CHARS"

# Update access stats for recalled memories
sqlite3 "$DB_PATH" "
UPDATE memories
SET last_accessed = strftime('%s','now'),
    access_count = access_count + 1
WHERE id IN (
    SELECT m.id FROM memories m
    JOIN memories_fts f ON f.rowid = m.id
    WHERE memories_fts MATCH '\"$QUERY_ESCAPED\"'
      AND m.agent LIKE '$AGENT'
      AND m.is_deleted = 0
    ORDER BY f.rank
    LIMIT $MAX_RESULTS
);" 2>/dev/null || true
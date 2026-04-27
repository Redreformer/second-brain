#!/bin/bash
# Second Brain — Prune stale and low-value memories
# Usage: prune.sh [db_path]

set -euo pipefail

DB_PATH="${SECOND_BRAIN_DB:-$HOME/.openclaw/memory/second-brain.db}"
NOW=$(date +%s)

echo "🧹 Pruning stale memories..."
echo ""

# 1. Soft-delete ephemeral memories older than 7 days
COUNT_EPHEMERAL=$(sqlite3 "$DB_PATH" "
UPDATE memories SET is_deleted = 1
WHERE durability = 'ephemeral'
  AND created_at < ($NOW - 7 * 86400)
  AND is_deleted = 0;
SELECT changes();")
echo "  Ephemeral (>7 days): $COUNT_EPHEMERAL pruned"

# 2. Reduce confidence of unaccessed medium memories older than 30 days
COUNT_DECAY=$(sqlite3 "$DB_PATH" "
UPDATE memories SET confidence = MAX(0.0, confidence - 0.1)
WHERE durability = 'medium'
  AND last_accessed < ($NOW - 30 * 86400)
  AND access_count = 0
  AND is_deleted = 0
  AND importance < 0.8;
SELECT changes();")
echo "  Medium (unaccessed >30d): $COUNT_DECAY confidence reduced"

# 3. Soft-delete durable memories with very low confidence older than 120 days
COUNT_DURABLE=$(sqlite3 "$DB_PATH" "
UPDATE memories SET is_deleted = 1
WHERE durability = 'durable'
  AND confidence < 0.3
  AND created_at < ($NOW - 120 * 86400)
  AND is_deleted = 0
  AND importance < 0.8;
SELECT changes();")
echo "  Durable (low conf >120d): $COUNT_DURABLE pruned"

# 4. Delete any memory with confidence below threshold
COUNT_LOW=$(sqlite3 "$DB_PATH" "
UPDATE memories SET is_deleted = 1
WHERE confidence < 0.1
  AND is_deleted = 0
  AND importance < 0.8;
SELECT changes();")
echo "  Very low confidence (<0.1): $COUNT_LOW pruned"

# 5. Hard delete memories that were soft-deleted more than 7 days ago
COUNT_HARD=$(sqlite3 "$DB_PATH" "
DELETE FROM memories
WHERE is_deleted = 1
  AND last_accessed < ($NOW - 7 * 86400);
SELECT changes();")
echo "  Hard delete (old soft-deletes): $COUNT_HARD removed"

# 6. Vacuum if significant space can be reclaimed
FRAGMENTATION=$(sqlite3 "$DB_PATH" "
SELECT (SELECT count(*) FROM memories WHERE is_deleted = 1) * 1.0 /
       NULLIF((SELECT count(*) FROM memories), 0);")
if (( $(echo "$FRAGMENTATION > 0.1" | bc -l 2>/dev/null || echo 0) )); then
    echo ""
    echo "  🗄️ Running VACUUM..."
    sqlite3 "$DB_PATH" "VACUUM;"
    echo "  Done."
fi

echo ""
TOTAL=$(sqlite3 "$DB_PATH" "SELECT count(*) FROM memories WHERE is_deleted = 0;")
echo "📊 Active memories remaining: $TOTAL"
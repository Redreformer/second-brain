#!/bin/bash
# Second Brain — Memory stats dashboard
# Usage: stats.sh [db_path]

set -euo pipefail

DB_PATH="${SECOND_BRAIN_DB:-$HOME/.openclaw/memory/second-brain.db}"

if [ ! -f "$DB_PATH" ]; then
    echo "❌ Database not found at $DB_PATH"
    echo "Run init-db.sh first."
    exit 1
fi

echo "🧠 Second Brain — Memory Dashboard"
echo "═══════════════════════════════════"
echo ""

# Total memories
TOTAL=$(sqlite3 "$DB_PATH" "SELECT count(*) FROM memories WHERE is_deleted = 0;")
echo "Total active memories: $TOTAL"
echo ""

# By agent
echo "By Agent:"
sqlite3 "$DB_PATH" "
SELECT '  ' || agent || ': ' || count(*)
FROM memories WHERE is_deleted = 0
GROUP BY agent ORDER BY count(*) DESC;"
echo ""

# By type
echo "By Type:"
sqlite3 "$DB_PATH" "
SELECT '  ' || type || ': ' || count(*)
FROM memories WHERE is_deleted = 0
GROUP BY type ORDER BY count(*) DESC;"
echo ""

# By durability
echo "By Durability:"
sqlite3 "$DB_PATH" "
SELECT '  ' || durability || ': ' || count(*)
FROM memories WHERE is_deleted = 0
GROUP BY durability;"
echo ""

# Average confidence & importance
echo "Average scores:"
sqlite3 "$DB_PATH" "
SELECT '  Confidence: ' || ROUND(AVG(confidence), 2) ||
       ' | Importance: ' || ROUND(AVG(importance), 2)
FROM memories WHERE is_deleted = 0;"
echo ""

# Top accessed
echo "Most accessed:"
sqlite3 "$DB_PATH" "
SELECT '  [' || access_count || 'x] ' || content
FROM memories WHERE is_deleted = 0
ORDER BY access_count DESC LIMIT 5;" 2>/dev/null | head -c 500
echo ""

# High importance
echo "Highest importance:"
sqlite3 "$DB_PATH" "
SELECT '  [importance=' || ROUND(importance,1) || '] ' || content
FROM memories WHERE is_deleted = 0
ORDER BY importance DESC LIMIT 5;" 2>/dev/null | head -c 500
echo ""

# Recently added
echo "Recently added (last 24h):"
sqlite3 "$DB_PATH" "
SELECT '  [' || type || '] ' || content
FROM memories WHERE is_deleted = 0
  AND created_at > (strftime('%s','now') - 86400)
ORDER BY created_at DESC LIMIT 5;" 2>/dev/null | head -c 500
echo ""

# Consolidations
CONSOL_COUNT=$(sqlite3 "$DB_PATH" "SELECT count(*) FROM consolidations WHERE is_active = 1;")
echo "Active consolidations: $CONSOL_COUNT"

# Soft-deleted count
DELETED=$(sqlite3 "$DB_PATH" "SELECT count(*) FROM memories WHERE is_deleted = 1;")
echo "Soft-deleted (pending cleanup): $DELETED"

# Database size
DB_SIZE=$(du -h "$DB_PATH" | cut -f1)
echo "Database size: $DB_SIZE"
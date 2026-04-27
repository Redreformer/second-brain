#!/bin/bash
# Second Brain — Initialize database
# Usage: init-db.sh [db_path]

set -euo pipefail

DB_PATH="${1:-$HOME/.openclaw/memory/second-brain.db}"
SCHEMA_PATH="$(dirname "$0")/../lib/schema.sql"

if [ -f "$DB_PATH" ]; then
    echo "Database already exists at $DB_PATH"
    echo "Run 'reset-db.sh' to wipe and recreate, or 'migrate-db.sh' to update schema."
    exit 0
fi

mkdir -p "$(dirname "$DB_PATH")"
sqlite3 "$DB_PATH" < "$SCHEMA_PATH"
echo "✅ Second Brain database created at $DB_PATH"
echo ""
sqlite3 "$DB_PATH" "SELECT 'Tables:', group_concat(name) FROM sqlite_master WHERE type='table';"
sqlite3 "$DB_PATH" "SELECT 'Indexes:', count(*) FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%';"
echo ""
echo "Memory types: identity, preference, goal, project, habit, decision, constraint, relationship, episode, reflection"
echo "Durability levels: ephemeral(7d), medium(30d), durable(365d)"
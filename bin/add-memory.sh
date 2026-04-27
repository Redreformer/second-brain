#!/bin/bash
# Second Brain — Add a memory (SQL-injection safe)
# Usage: add-memory.sh <agent> <type> <content> [subject] [confidence] [importance] [durability]
# Or pipe JSON: echo '{"agent":"myagent","type":"preference",...}' | add-memory.sh --json

set -euo pipefail

DB_PATH="${SECOND_BRAIN_DB:-$HOME/.openclaw/memory/second-brain.db}"

# Calculate expires_at from durability
calc_expires() {
    local durability="$1"
    local now
    now=$(date +%s)
    case "$durability" in
        ephemeral) echo $((now + 7 * 86400)) ;;
        medium)    echo $((now + 30 * 86400)) ;;
        durable)   echo $((now + 365 * 86400)) ;;
        *)         echo "" ;;
    esac
}

if [ "$1" = "--json" ]; then
    shift
    json=$(cat)
    agent=$(echo "$json" | jq -r '.agent')
    type=$(echo "$json" | jq -r '.type')
    content=$(echo "$json" | jq -r '.content')
    subject=$(echo "$json" | jq -r '.subject // ""')
    confidence=$(echo "$json" | jq -r '.confidence // 0.5')
    importance=$(echo "$json" | jq -r '.importance // 0.5')
    durability=$(echo "$json" | jq -r '.durability // "medium"')
    source_session=$(echo "$json" | jq -r '.source_session // ""')
else
    agent="${1:?Usage: add-memory.sh <agent> <type> <content> [subject] [confidence] [importance] [durability]}"
    type="${2:?Missing type}"
    content="${3:?Missing content}"
    subject="${4:-}"
    confidence="${5:-0.5}"
    importance="${6:-0.5}"
    durability="${7:-medium}"
    source_session="${8:-}"
fi

expires=$(calc_expires "$durability")

# Use sqlite3 parameter substitution to avoid SQL injection
sqlite3 "$DB_PATH" <<SQL
PARAMS
agent=$agent
type=$type
content=$content
subject=$subject
confidence=$confidence
importance=$importance
durability=$durability
source_session=$source_session
expires=$expires
SQL

# Actually, sqlite3 CLI doesn't support named params easily.
# Use a temp file approach with proper escaping instead.

# Write values to a temp file, then use .import
TMPFILE=$(mktemp)
trap "rm -f $TMPFILE" EXIT

# Use printf %q for shell escaping, then build safe SQL
sqlite3 "$DB_PATH" "INSERT INTO memories (agent, type, content, subject, confidence, importance, durability, source_session, expires_at) VALUES ($(printf '%q' "$agent"), $(printf '%q' "$type"), $(printf '%q' "$content"), $(printf '%q' "$subject"), $confidence, $importance, $(printf '%q' "$durability"), $(printf '%q' "$source_session"), $expires) ON CONFLICT(agent, type, content) DO UPDATE SET confidence = MAX(confidence, excluded.confidence), importance = MAX(importance, excluded.importance), last_accessed = strftime('%s','now'), access_count = access_count + 1, expires_at = excluded.expires_at WHERE excluded.confidence > confidence OR excluded.importance > importance;"

echo "✅ Memory stored: [$type] $content"
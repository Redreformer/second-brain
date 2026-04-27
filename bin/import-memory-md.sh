#!/bin/bash
# Second Brain — Import memories from a MEMORY.md file
# Usage: import-memory-md.sh <agent_name> <path_to_memory_md>
#
# This is a one-time import script. It parses MEMORY.md sections
# and creates typed memories from them.
#
# Example:
#   bash bin/import-memory-md.sh myagent ~/.openclaw/workspace/MEMORY.md

set -euo pipefail

AGENT="${1:?Usage: import-memory-md.sh <agent_name> <memory_md_path>}"
MEMORY_FILE="${2:?Please provide path to MEMORY.md}"

ADD="$(dirname "$0")/add-memory.py"

if [ ! -f "$MEMORY_FILE" ]; then
    echo "File not found: $MEMORY_FILE"
    exit 1
fi

echo "Importing memories from $MEMORY_FILE for agent '$AGENT'..."
echo ""

# === Example imports ===
# Customize these for your own agent's context.
# The script below shows the format — edit or replace with your own memories.

# Identity
python3 "$ADD" "$AGENT" identity "Agent name: $AGENT" "who" 0.99 0.9 durable

# Preferences
python3 "$ADD" "$AGENT" preference "Uses Ollama for all LLM calls (zero-spend)" "spending" 0.99 0.95 durable

# Constraints
python3 "$ADD" "$AGENT" constraint "No paid APIs — free tools only" "financial" 0.99 0.95 durable

# Projects
python3 "$ADD" "$AGENT" project "Second Brain skill: compounding memory for OpenClaw agents" "second-brain" 0.95 0.8 medium

# Goals
python3 "$ADD" "$AGENT" goal "Build compounding memory for AI agents" "memory" 0.9 0.85 medium

# Reflections
python3 "$ADD" "$AGENT" reflection "Memory is the biggest unsolved problem for AI agents, flat files don't scale" "memory" 0.85 0.85 durable

echo ""
echo "✅ Import complete for agent '$AGENT'"
echo "Run: python3 $(dirname "$0")/stats.py"
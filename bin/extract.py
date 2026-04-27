#!/usr/bin/env python3
"""Second Brain — Auto-extract facts from conversation text via Ollama"""

import sqlite3
import sys
import json
import time
import os
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))
EXTRACT_PROMPT = (SKILL_DIR / "lib" / "extract-prompt.md").read_text()
RATE_FILE = Path.home() / ".openclaw" / "memory" / "last-extraction.json"
DURABILITY_DAYS = {"ephemeral": 7, "medium": 30, "durable": 365}

def check_rate_limit(agent, cooldown=300):
    """Return True if enough time has passed since last extraction for this agent."""
    if RATE_FILE.exists():
        data = json.loads(RATE_FILE.read_text())
        last = data.get(agent, 0)
        if time.time() - last < cooldown:
            return False
    return True

def record_extraction(agent):
    RATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if RATE_FILE.exists():
        data = json.loads(RATE_FILE.read_text())
    data[agent] = time.time()
    RATE_FILE.write_text(json.dumps(data))

def extract(agent, conversation_text, model="ollama/glm-5.1:cloud"):
    if not DB_PATH.exists():
        print("❌ Database not found")
        sys.exit(1)

    if not check_rate_limit(agent):
        remaining = 300 - (time.time() - json.loads(RATE_FILE.read_text()).get(agent, 0))
        print(f"⏳ Rate limited — {remaining:.0f}s until next extraction")
        return

    if len(conversation_text.strip()) < 50:
        print("⏭️ Conversation too short, skipping extraction")
        return

    # Call Ollama via CLI
    full_prompt = f"{EXTRACT_PROMPT}\n\n{conversation_text}"

    try:
        result = subprocess.run(
            ["ollama", "run", model.replace("ollama/", ""), full_prompt],
            capture_output=True, text=True, timeout=120
        )
        response = result.stdout.strip()
    except Exception as e:
        print(f"❌ Ollama call failed: {e}")
        return

    # Parse JSON from response (handle markdown code blocks)
    response = response.replace("```json", "").replace("```", "").strip()
    try:
        facts = json.loads(response)
    except json.JSONDecodeError:
        print(f"❌ Could not parse extraction output as JSON")
        print(f"   Raw: {response[:200]}")
        return

    if not facts:
        print("⏭️ No facts worth extracting")
        return

    # Insert each fact
    conn = sqlite3.connect(str(DB_PATH))
    now = time.time()
    inserted = 0

    for fact in facts[:3]:  # max 3 per extraction
        mtype = fact.get("type", "episode")
        content = fact.get("content", "")
        subject = fact.get("subject", "")
        confidence = float(fact.get("confidence", 0.5))
        importance = float(fact.get("importance", 0.5))
        durability = fact.get("durability", "medium")
        expires = now + DURABILITY_DAYS.get(durability, 30) * 86400

        if not content:
            continue

        try:
            conn.execute("""
                INSERT INTO memories (agent, type, content, subject, confidence,
                                     importance, durability, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent, type, content) DO UPDATE SET
                    confidence = MAX(confidence, excluded.confidence),
                    importance = MAX(importance, excluded.importance),
                    last_accessed = strftime('%s','now'),
                    access_count = access_count + 1,
                    expires_at = CASE
                        WHEN excluded.confidence > confidence OR excluded.importance > importance
                        THEN excluded.expires_at ELSE expires_at END
            """, (agent, mtype, content, subject, confidence, importance, durability, expires))
            inserted += 1
        except Exception as e:
            print(f"⚠️ Skipped: {e}")

    conn.commit()
    conn.close()
    record_extraction(agent)
    print(f"✅ Extracted {inserted} memories for {agent}")

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        # agent + file path or inline text
        agent = sys.argv[1]
        source = sys.argv[2]
        model = sys.argv[3] if len(sys.argv) > 3 else "ollama/glm-5.1:cloud"

        if os.path.isfile(source):
            conversation_text = Path(source).read_text()
        else:
            conversation_text = source

        extract(agent, conversation_text, model)
    else:
        print("Usage: extract.py <agent> <conversation_file_or_text> [model]")
        print("   or: extract.py --stdin <agent> [model]  (pipe conversation)")
        sys.exit(1)
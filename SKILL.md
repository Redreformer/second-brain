# Second Brain — OpenClaw Skill

_Compounding memory for AI agents. SQLite + FTS5. Mercury-inspired._

## What It Does

Gives your agent persistent, searchable, auto-managed memory that compounds over time — instead of a flat MEMORY.md file that grows forever.

## Architecture

- **Database:** `~/.openclaw/memory/second-brain.db` (SQLite + FTS5)
- **Config:** `~/.openclaw/skills/second-brain/lib/config.yaml`
- **Scripts:** `~/.openclaw/skills/second-brain/bin/`
- **Audit log:** `~/.openclaw/memory/prune-audit.jsonl`

## Memory Types

| Type | What It Stores | Example |
|------|---------------|---------|
| identity | Who the user is | Name, timezone, accounts |
| preference | Likes/dislikes | "Prefers dark mode" |
| goal | Current objectives | "Build compounding memory" |
| project | Active projects | "iOS game development" |
| habit | Recurring patterns | "Checks Twitter for AI tools" |
| decision | Choices made | "Using Ollama only" |
| constraint | Hard rules | "No paid APIs" |
| relationship | People & roles | "Partner: Alex" |
| episode | Notable events | "Launched v1.0" |
| reflection | Learned insights | "Memory is the biggest agent problem" |

## Durability & Decay

| Level | Lives For | Auto-Prune |
|-------|-----------|------------|
| ephemeral | 7 days | Deleted after expiry |
| medium | 30 days | Confidence reduced if unaccessed |
| durable | 365 days | Only pruned if low confidence |

## Commands (Slash Commands)

```
/memory              — Show memory dashboard
/memory search QUERY — Search memories
/memory remember TEXT — Bookmark a memory (importance=1.0, durable)
/memory remember TYPE|TEXT — Remember with type (e.g. "preference|Loves pizza")
/memory forget TEXT  — Soft-delete matching memories (protects importance ≥0.8)
/memory consolidate  — Run consolidation now (profile + active-state + reflections)
/memory prune        — Run pruning now
/memory stats        — Detailed statistics
/memory help         — Show this help
```

## Integration Hooks

### Pre-Response Recall

Before responding to a substantive user message, recall relevant memories:
```bash
python3 ~/.openclaw/skills/second-brain/bin/recall-hook.py YOUR_AGENT_NAME "user message here"
```
- Returns formatted context block or empty for trivial messages
- Updates access stats automatically

### Post-Conversation Extraction
```bash
python3 ~/.openclaw/skills/second-brain/bin/extract.py YOUR_AGENT_NAME "conversation text"
```
- Extracts 0-3 facts per conversation
- Rate limited (1 per 5 min per agent)

### Auto-Consolidation

Run daily during heartbeat:
```bash
python3 ~/.openclaw/skills/second-brain/bin/consolidate.py YOUR_AGENT_NAME
python3 ~/.openclaw/skills/second-brain/bin/consolidate.py YOUR_AGENT_NAME --dry-run  # preview
python3 ~/.openclaw/skills/second-brain/bin/consolidate.py YOUR_AGENT_NAME --force   # override 4h rate limit
```
Generates: profile summary, active-state summary, reflections (stored as memories)

### Pruning

Run daily during heartbeat:
```bash
python3 ~/.openclaw/skills/second-brain/bin/prune.py              # run pruning
python3 ~/.openclaw/skills/second-brain/bin/prune.py --dry-run   # preview only
python3 ~/.openclaw/skills/second-brain/bin/prune.py --verbose    # show each pruned memory
```
- 🛡️ Never prunes importance ≥0.8
- Audit log at `~/.openclaw/memory/prune-audit.jsonl`

### Cross-Agent Sharing & Utilities

```bash
# List all agents with memories
python3 ~/.openclaw/skills/second-brain/bin/share.py --list

# Search another agent's memories
python3 ~/.openclaw/skills/second-brain/bin/share.py --search OTHER_AGENT "query"

# Export memories as JSON or Markdown
python3 ~/.openclaw/skills/second-brain/bin/share.py --export YOUR_AGENT_NAME
python3 ~/.openclaw/skills/second-brain/bin/share.py --export-md YOUR_AGENT_NAME

# Find near-duplicate memories
python3 ~/.openclaw/skills/second-brain/bin/share.py --dedup YOUR_AGENT_NAME

# Merge near-duplicates
python3 ~/.openclaw/skills/second-brain/bin/share.py --merge-duplicates YOUR_AGENT_NAME
```

### Emotional Tagging

Add sentiment to memories for context-aware recall:
```
/memory remember episode|Got promoted at work|positive
/memory remember constraint|No spending rule|negative
```
Sentiment is stored in the subject field and searchable via FTS5.

### Heartbeat Schedule

Add to HEARTBEAT.md:
```
- Run consolidation once per day (if >4h since last)
- Run pruning once per day
- Check memory stats for anomalies
```

## Manual Commands

### Add a Memory
```bash
python3 ~/.openclaw/skills/second-brain/bin/add-memory.py AGENT_NAME identity "User is from Liverpool" "location" 0.95 0.85 durable
```

### Search Memories
```bash
python3 ~/.openclaw/skills/second-brain/bin/recall.py "spending budget" AGENT_NAME 5 900
python3 ~/.openclaw/skills/second-brain/bin/recall.py --context "agent fleet" AGENT_NAME
```

### Memory Dashboard
```bash
python3 ~/.openclaw/skills/second-brain/bin/stats.py
```

## Scoring

Every memory has:
- **Confidence** (0-1): How certain is this fact?
- **Importance** (0-1): How much does it matter?
- **Composite recall score**: relevance(0.4) + importance(0.3) + recency(0.2) + frequency(0.1)

## Conflict Resolution

- Same content, higher confidence → update confidence, refresh timestamp
- Contradictory content → keep higher confidence, or newer if equal
- Important memories (importance > 0.8) are **never pruned**

## Files

```
~/.openclaw/skills/second-brain/
├── SKILL.md              ← this file
├── lib/
│   ├── schema.sql        ← database schema
│   ├── config.yaml       ← tunable parameters
│   └── extract-prompt.md ← extraction prompt template
└── bin/
    ├── init-db.sh         ← create database
    ├── add-memory.py      ← add a memory (SQL-safe)
    ├── add-memory.sh      ← (legacy, use .py instead)
    ├── recall.py          ← search + rank memories (CLI)
    ├── recall-hook.py     ← pre-response recall (OpenClaw integration)
    ├── consolidate.py      ← auto-consolidation (profile + active-state + reflections)
    ├── prune.py           ← decay & cleanup (Python, with audit log)
    ├── prune.sh           ← decay & cleanup (legacy bash version)
    ├── extract.py          ← post-conversation fact extraction via Ollama
    ├── share.py             ← cross-agent sharing, export, dedup
    ├── memory-cmd.py       ← slash command handler (/memory)
    └── import-memory-md.sh ← one-time MEMORY.md import
```

## Cost

£0 — all operations use local SQLite. Extraction/consolidation use Ollama (free with Pro).

## Phases Status

| Phase | Status | Description |
|-------|--------|-------------|
| 1. Foundation | ✅ | SQLite + FTS5 schema, CRUD, import |
| 2. Extraction | ✅ | Auto-extract facts from conversations |
| 3. Recall | ✅ | Pre-response memory injection |
| 4. Consolidation | ✅ | Profile/active-state/reflections via Ollama |
| 5. Pruning | ✅ | Decay, cleanup, audit logging |
| 6. Integration | ✅ | Slash commands, heartbeat, full skill |
| 7. Polish | ✅ | Cross-agent sharing, dedup, export |
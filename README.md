# Second Brain 🧠

> Compounding memory for AI agents. SQLite + FTS5. Inspired by [Mercury](https://github.com/cosmicstack-labs/mercury-agent).

Tired of flat `MEMORY.md` files that grow forever and can't be searched? Second Brain gives your OpenClaw agent persistent, searchable, self-managing memory that compounds over time.

## Features

- **10 memory types** — identity, preference, goal, project, habit, decision, constraint, relationship, episode, reflection
- **FTS5 full-text search** with composite scoring (relevance + importance + recency + frequency)
- **Auto-extraction** — pulls facts from conversations via Ollama
- **Consolidation** — generates profile summaries, active states, and reflections
- **Pruning with decay** — ephemeral/medium/durable tiers with confidence decay
- **Cross-agent sharing** — agents can search each other's memories
- **Export** — JSON and Markdown, no lock-in
- **Dedup detection** — finds and merges near-duplicate memories
- **Zero dependencies** — Python stdlib + SQLite only (Ollama for extraction/consolidation)
- **£0 cost** — everything runs locally

## Quick Start

### 1. Initialize the database

```bash
bash bin/init-db.sh
```

This creates `~/.openclaw/memory/second-brain.db` with the FTS5 schema.

### 2. Install as an OpenClaw skill

Copy the `second-brain/` folder to `~/.openclaw/skills/second-brain/`:

```bash
cp -r second-brain/ ~/.openclaw/skills/second-brain/
```

### 3. Add to your AGENTS.md

```markdown
### 🧠 Second Brain — Pre-Response Recall

Before responding to a substantive user message, run:
\```bash
python3 ~/.openclaw/skills/second-brain/bin/recall-hook.py YOUR_AGENT_NAME "<user message>"
\```
If it returns recalled memories, incorporate them into your response naturally.
```

### 4. Import existing memories (optional)

If you have a `MEMORY.md` file:

```bash
bash bin/import-memory-md.sh YOUR_AGENT_NAME ~/.openclaw/workspace/MEMORY.md
```

### 5. Set up heartbeat maintenance

Add to your `HEARTBEAT.md`:

```markdown
## Second Brain Maintenance
- Run consolidation once per day: `python3 ~/.openclaw/skills/second-brain/bin/consolidate.py YOUR_AGENT_NAME`
- Run pruning once per day: `python3 ~/.openclaw/skills/second-brain/bin/prune.py`
```

## Slash Commands

```
/memory              — Show memory dashboard
/memory search QUERY — Search memories
/memory remember TEXT — Bookmark a memory (durable, importance=1.0)
/memory remember TYPE|TEXT — Remember with type (e.g. "preference|Loves pizza")
/memory forget TEXT  — Soft-delete matching memories (protects importance ≥0.8)
/memory consolidate  — Run consolidation now
/memory prune        — Run pruning now
/memory stats        — Detailed statistics
/memory help         — Show this help
```

## Architecture

```
~/.openclaw/skills/second-brain/
├── SKILL.md              ← full documentation
├── lib/
│   ├── schema.sql        ← database schema (FTS5 + triggers)
│   ├── config.yaml       ← tunable parameters
│   └── extract-prompt.md ← extraction prompt template
└── bin/
    ├── init-db.sh          ← create database
    ├── add-memory.py       ← add a memory
    ├── recall.py            ← search + rank memories (CLI)
    ├── recall-hook.py       ← pre-response recall (OpenClaw integration)
    ├── consolidate.py       ← auto-consolidation (profile + active-state + reflections)
    ├── prune.py             ← decay & cleanup with audit logging
    ├── extract.py           ← post-conversation fact extraction via Ollama
    ├── share.py             ← cross-agent sharing, export, dedup
    ├── memory-cmd.py        ← slash command handler
    └── import-memory-md.sh  ← one-time MEMORY.md import
```

## Memory Types

| Type | What It Stores | Example |
|------|---------------|---------|
| identity | Who the user is | Name, timezone, accounts |
| preference | Likes/dislikes | "Prefers dark mode" |
| goal | Current objectives | "Build compounding memory" |
| project | Active projects | "SpinAndWin iOS game" |
| habit | Recurring patterns | "Explores AI tools on Twitter" |
| decision | Choices made | "Using Ollama Pro only" |
| constraint | Hard rules | "Never spend on paid APIs" |
| relationship | People & roles | "Kids: Stephen, Mo, Georgia" |
| episode | Notable events | "Completed Second Brain Phase 7" |
| reflection | Learned insights | "Memory is the biggest agent problem" |

## Durability Tiers

| Level | Lives For | Auto-Prune |
|-------|-----------|------------|
| ephemeral | 7 days | Deleted after expiry |
| medium | 30 days | Confidence reduced if unaccessed |
| durable | 365 days | Only pruned if low confidence |

## Scoring

Every memory gets a composite recall score:

```
score = relevance(0.4) + importance(0.3) + recency(0.2) + frequency(0.1)
```

Weights are configurable in `lib/config.yaml`.

## Conflict Resolution

- Same content, higher confidence → update confidence, refresh timestamp
- Contradictory content → keep higher confidence, or newer if equal
- Important memories (importance > 0.8) are **never pruned**

## Cross-Agent Sharing

```bash
# List all agents with memories
python3 bin/share.py --list

# Search another agent's memories
python3 bin/share.py --search denise "project status"

# Export memories
python3 bin/share.py --export markai        # JSON
python3 bin/share.py --export-md markai     # Markdown

# Find and merge near-duplicates
python3 bin/share.py --dedup markai
python3 bin/share.py --merge-duplicates markai
```

## Configuration

Edit `lib/config.yaml` to customize:

- Durability tier lengths
- Extraction rate limits and model
- Recall weights and character budget
- Consolidation frequency
- Pruning thresholds and decay rates
- Cross-agent sharing settings

## Requirements

- **Python 3.11+** (stdlib only — no pip installs needed)
- **SQLite3** with FTS5 support (included in Python stdlib)
- **Ollama** (for extraction and consolidation — uses your local/cloud model)

## License

MIT — see [LICENSE](LICENSE).

## Credits

Inspired by [Mercury Agent](https://github.com/cosmicstack-labs/mercury-agent)'s compounding memory concept. Built for [OpenClaw](https://openclaw.ai).
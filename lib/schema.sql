-- Second Brain Schema
-- SQLite + FTS5 memory store for OpenClaw agents

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Main memories table
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,               -- which agent extracted this (markai, denise, robbie)
    type TEXT NOT NULL,                -- identity, preference, goal, project, habit, decision, constraint, relationship, episode, reflection
    content TEXT NOT NULL,             -- the actual memory
    subject TEXT,                      -- what this memory is about (for grouping)
    confidence REAL NOT NULL DEFAULT 0.5,    -- 0-1 how certain
    importance REAL NOT NULL DEFAULT 0.5,     -- 0-1 how much it matters
    durability TEXT NOT NULL DEFAULT 'medium', -- ephemeral(7d), medium(30d), durable(365d)
    source_session TEXT,               -- which conversation this came from
    created_at REAL NOT NULL DEFAULT (strftime('%s','now')),
    last_accessed REAL NOT NULL DEFAULT (strftime('%s','now')),
    access_count INTEGER NOT NULL DEFAULT 0,
    expires_at REAL,                   -- auto-calculated from durability
    is_deleted INTEGER NOT NULL DEFAULT 0,    -- soft delete
    UNIQUE(agent, type, content)        -- prevent exact duplicates
);

-- Consolidations table (summaries & reflections)
CREATE TABLE IF NOT EXISTS consolidations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    summary_type TEXT NOT NULL,        -- profile, active_state, reflection
    content TEXT NOT NULL,
    period_start REAL,                -- time range this covers
    period_end REAL,
    created_at REAL NOT NULL DEFAULT (strftime('%s','now')),
    is_active INTEGER NOT NULL DEFAULT 1
);

-- FTS5 full-text search index
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content,
    subject,
    type,
    content='memories',
    content_rowid='id',
    tokenize='porter unicode61'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, subject, type)
    VALUES (new.id, new.content, new.subject, new.type);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, subject, type)
    VALUES ('delete', old.id, old.content, old.subject, old.type);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, subject, type)
    VALUES ('delete', old.id, old.content, old.subject, old.type);
    INSERT INTO memories_fts(rowid, content, subject, type)
    VALUES (new.id, new.content, new.subject, new.type);
END;

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_memories_agent ON memories(agent);
CREATE INDEX IF NOT EXISTS idx_memories_type ON memories(type);
CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at);
CREATE INDEX IF NOT EXISTS idx_memories_importance ON memories(importance DESC);
CREATE INDEX IF NOT EXISTS idx_memories_agent_type ON memories(agent, type);
CREATE INDEX IF NOT EXISTS idx_memories_expires ON memories(expires_at) WHERE expires_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_memories_not_deleted ON memories(id) WHERE is_deleted = 0;

-- Indexes on consolidations
CREATE INDEX IF NOT EXISTS idx_consolidations_agent ON consolidations(agent);
CREATE INDEX IF NOT EXISTS idx_consolidations_type ON consolidations(summary_type);
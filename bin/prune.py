#!/usr/bin/env python3
"""Second Brain — Decay & Pruning (Phase 5)

Automatically removes stale and low-value memories based on durability,
confidence, access patterns, and age. Protects important memories.

Usage:
  python3 prune.py [--dry-run] [--agent myagent] [--verbose]

Pruning Rules (from config.yaml):
  1. Ephemeral memories older than 7 days → soft-delete
  2. Medium memories unaccessed for 30+ days → reduce confidence by 0.1
  3. Durable memories with confidence < 0.3 and older than 120 days → soft-delete
  4. Any memory with confidence < 0.1 → soft-delete
  5. Hard-delete soft-deleted memories older than 7 days
  6. NEVER prune memories with importance > 0.8 (hard rule)

Audit log written to: ~/.openclaw/memory/prune-audit.jsonl
"""

import sqlite3
import sys
import json
import time
import os
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))
AUDIT_FILE = Path.home() / ".openclaw" / "memory" / "prune-audit.jsonl"

# Config defaults (match config.yaml)
EPHEMERAL_MAX_AGE_DAYS = 7
MEDIUM_MAX_UNACCESSED_DAYS = 30
DURABLE_LOW_CONFIDENCE_DAYS = 120
MIN_CONFIDENCE_THRESHOLD = 0.1
PROTECT_IMPORTANCE_ABOVE = 0.8
CONFIDENCE_DECAY_RATE = 0.1
SOFT_DELETE_RETENTION_DAYS = 7
DAY_SECONDS = 86400


def audit_log(action, memory_id, agent, mtype, content_preview, reason, details=None):
    """Append a prune action to the audit log."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "memory_id": memory_id,
        "agent": agent,
        "type": mtype,
        "content_preview": content_preview[:100],
        "reason": reason,
    }
    if details:
        entry["details"] = details

    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(AUDIT_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def prune(dry_run=False, agent=None, verbose=False):
    """Run the pruning pipeline."""
    if not DB_PATH.exists():
        print("❌ Database not found at", DB_PATH)
        sys.exit(1)

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    now = time.time()

    stats = {
        "ephemeral_expired": 0,
        "medium_decayed": 0,
        "durable_low_conf": 0,
        "very_low_conf": 0,
        "hard_deleted": 0,
        "protected": 0,
        "vacuumed": False,
    }

    agent_filter = agent if agent else "%"

    print("🧹 Pruning stale memories...")
    if dry_run:
        print("   (DRY RUN — no changes will be made)")
    print()

    # === Rule 1: Ephemeral memories older than 7 days ===
    cutoff_ephemeral = now - EPHEMERAL_MAX_AGE_DAYS * DAY_SECONDS
    ephemeral_rows = conn.execute("""
        SELECT id, agent, type, content, confidence, importance, created_at
        FROM memories
        WHERE durability = 'ephemeral'
          AND created_at < ?
          AND is_deleted = 0
          AND agent LIKE ?
          AND importance < ?
    """, (cutoff_ephemeral, agent_filter, PROTECT_IMPORTANCE_ABOVE)).fetchall()

    for r in ephemeral_rows:
        age_days = (now - r['created_at']) / DAY_SECONDS
        if verbose:
            print(f"   🗑️ [ephemeral] id={r['id']} age={age_days:.0f}d: {r['content'][:60]}...")

        if not dry_run:
            conn.execute("UPDATE memories SET is_deleted = 1 WHERE id = ?", (r['id'],))
            audit_log("soft_delete", r['id'], r['agent'], r['type'], r['content'],
                      "ephemeral_expired", {"age_days": round(age_days)})

    stats["ephemeral_expired"] = len(ephemeral_rows)

    # === Rule 2: Medium memories unaccessed for 30+ days → confidence decay ===
    cutoff_medium = now - MEDIUM_MAX_UNACCESSED_DAYS * DAY_SECONDS
    medium_rows = conn.execute("""
        SELECT id, agent, type, content, confidence, importance, last_accessed, access_count
        FROM memories
        WHERE durability = 'medium'
          AND last_accessed < ?
          AND access_count = 0
          AND is_deleted = 0
          AND agent LIKE ?
          AND importance < ?
    """, (cutoff_medium, agent_filter, PROTECT_IMPORTANCE_ABOVE)).fetchall()

    for r in medium_rows:
        old_conf = r['confidence']
        new_conf = max(0.0, old_conf - CONFIDENCE_DECAY_RATE)
        if verbose:
            print(f"   📉 [medium] id={r['id']} conf: {old_conf:.2f} → {new_conf:.2f}: {r['content'][:60]}...")

        if not dry_run:
            conn.execute("UPDATE memories SET confidence = ? WHERE id = ?", (new_conf, r['id']))
            audit_log("decay_confidence", r['id'], r['agent'], r['type'], r['content'],
                      "medium_unaccessed", {"old_confidence": old_conf, "new_confidence": new_conf})

    stats["medium_decayed"] = len(medium_rows)

    # === Rule 3: Durable memories with low confidence older than 120 days ===
    cutoff_durable = now - DURABLE_LOW_CONFIDENCE_DAYS * DAY_SECONDS
    durable_rows = conn.execute("""
        SELECT id, agent, type, content, confidence, importance, created_at
        FROM memories
        WHERE durability = 'durable'
          AND confidence < 0.3
          AND created_at < ?
          AND is_deleted = 0
          AND agent LIKE ?
          AND importance < ?
    """, (cutoff_durable, agent_filter, PROTECT_IMPORTANCE_ABOVE)).fetchall()

    for r in durable_rows:
        age_days = (now - r['created_at']) / DAY_SECONDS
        if verbose:
            print(f"   🗑️ [durable/low-conf] id={r['id']} age={age_days:.0f}d conf={r['confidence']:.2f}: {r['content'][:60]}...")

        if not dry_run:
            conn.execute("UPDATE memories SET is_deleted = 1 WHERE id = ?", (r['id'],))
            audit_log("soft_delete", r['id'], r['agent'], r['type'], r['content'],
                      "durable_low_confidence", {"age_days": round(age_days), "confidence": r['confidence']})

    stats["durable_low_conf"] = len(durable_rows)

    # === Rule 4: Any memory with confidence below threshold ===
    low_conf_rows = conn.execute("""
        SELECT id, agent, type, content, confidence, importance
        FROM memories
        WHERE confidence < ?
          AND is_deleted = 0
          AND agent LIKE ?
          AND importance < ?
    """, (MIN_CONFIDENCE_THRESHOLD, agent_filter, PROTECT_IMPORTANCE_ABOVE)).fetchall()

    for r in low_conf_rows:
        if verbose:
            print(f"   🗑️ [very-low-conf] id={r['id']} conf={r['confidence']:.2f}: {r['content'][:60]}...")

        if not dry_run:
            conn.execute("UPDATE memories SET is_deleted = 1 WHERE id = ?", (r['id'],))
            audit_log("soft_delete", r['id'], r['agent'], r['type'], r['content'],
                      "very_low_confidence", {"confidence": r['confidence']})

    stats["very_low_conf"] = len(low_conf_rows)

    # === Count protected memories (importance >= 0.8, would have been pruned) ===
    # This is informational — we never prune these
    protected_count = conn.execute("""
        SELECT COUNT(*) FROM memories
        WHERE is_deleted = 0 AND importance >= ?
          AND agent LIKE ?
          AND (
            (durability = 'ephemeral' AND created_at < ?)
            OR (durability = 'durable' AND confidence < 0.3 AND created_at < ?)
            OR confidence < ?
          )
    """, (PROTECT_IMPORTANCE_ABOVE, agent_filter,
          cutoff_ephemeral, cutoff_durable, MIN_CONFIDENCE_THRESHOLD)).fetchone()[0]
    stats["protected"] = protected_count

    # === Rule 5: Hard-delete soft-deleted memories older than retention period ===
    cutoff_hard = now - SOFT_DELETE_RETENTION_DAYS * DAY_SECONDS
    hard_delete_rows = conn.execute("""
        SELECT id, agent, type, content FROM memories
        WHERE is_deleted = 1
          AND last_accessed < ?
    """, (cutoff_hard,)).fetchall()

    for r in hard_delete_rows:
        if verbose:
            print(f"   💀 [hard-delete] id={r['id']}: {r['content'][:60]}...")

        if not dry_run:
            conn.execute("DELETE FROM memories WHERE id = ?", (r['id'],))
            audit_log("hard_delete", r['id'], r['agent'], r['type'], r['content'],
                      "soft_delete_expired")

    stats["hard_deleted"] = len(hard_delete_rows)

    # Commit all changes
    if not dry_run:
        conn.commit()

    # === Rule 6: Vacuum if significant space can be reclaimed ===
    total_rows = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    deleted_rows = conn.execute("SELECT COUNT(*) FROM memories WHERE is_deleted = 1").fetchone()[0]
    fragmentation = deleted_rows / total_rows if total_rows > 0 else 0

    if fragmentation > 0.1 and not dry_run:
        print("   🗄️ Running VACUUM...")
        conn.execute("VACUUM")
        stats["vacuumed"] = True

    conn.close()

    # === Print summary ===
    print(f"  Ephemeral (>7 days): {stats['ephemeral_expired']} pruned")
    print(f"  Medium (unaccessed >30d): {stats['medium_decayed']} confidence reduced")
    print(f"  Durable (low conf >120d): {stats['durable_low_conf']} pruned")
    print(f"  Very low confidence (<{MIN_CONFIDENCE_THRESHOLD}): {stats['very_low_conf']} pruned")
    print(f"  Hard delete (old soft-deletes): {stats['hard_deleted']} removed")
    if stats['protected'] > 0:
        print(f"  🛡️ Protected (importance ≥{PROTECT_IMPORTANCE_ABOVE}): {stats['protected']} kept")
    if stats['vacuumed']:
        print(f"  🗄️ VACUUM: database compacted")
    print()

    if dry_run:
        print("(DRY RUN — no changes were made)")
    else:
        conn2 = sqlite3.connect(str(DB_PATH))
        active = conn2.execute("SELECT COUNT(*) FROM memories WHERE is_deleted = 0").fetchone()[0]
        conn2.close()
        print(f"📊 Active memories remaining: {active}")

    # Write run stats to audit
    if not dry_run:
        audit_log("prune_run", 0, "system", "system", "",
                  "completed", stats)

    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Second Brain Pruning")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be pruned without making changes")
    parser.add_argument("--agent", default=None, help="Only prune memories for a specific agent")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show individual memories being pruned")

    args = parser.parse_args()
    result = prune(dry_run=args.dry_run, agent=args.agent, verbose=args.verbose)

    if args.dry_run and any(v > 0 for k, v in result.items() if k not in ("protected", "vacuumed")):
        print()
        print("Run without --dry-run to apply these changes.")
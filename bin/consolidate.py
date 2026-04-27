#!/usr/bin/env python3
"""Second Brain — Auto-Consolidation (Phase 4)

Periodically builds summaries and reflections from accumulated memories.
Calls Ollama to generate: profile summary, active-state summary, and reflections.

Usage:
  python3 consolidate.py <agent> [--dry-run] [--force] [--model ollama/glm-5.1:cloud]

Output: Stores consolidations in the database, optionally updates MEMORY.md
"""

import sqlite3
import sys
import json
import time
import os
import re
import subprocess
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(os.environ.get("SECOND_BRAIN_DB",
    str(Path.home() / ".openclaw" / "memory" / "second-brain.db")))
SKILL_DIR = Path(__file__).resolve().parent.parent
MEMORY_MD = Path.home() / ".openclaw" / "workspace" / "MEMORY.md"

DEFAULT_MODEL = "ollama/glm-5.1:cloud"


def strip_thinking(text):
    """Strip chain-of-thought thinking blocks and ANSI codes from model output."""
    # Strip ANSI escape codes
    ansi_re = re.compile(r'\x1b\[[0-9;]*[a-zA-Z]')
    text = ansi_re.sub('', text)

    # Strip "Thinking...\n...\n...done thinking.\n" blocks
    thinking_re = re.compile(
        r'Thinking\.\.\..*?(?:\.\.\.done thinking\.|</thinking>)\s*',
        re.DOTALL | re.IGNORECASE
    )
    text = thinking_re.sub('', text)

    # Strip <think>...</think> blocks
    think_tag_re = re.compile(r'<think>.*?</think>\s*', re.DOTALL)
    text = think_tag_re.sub('', text)

    return text.strip()


def clean_wrapped_text(text):
    """Fix terminal word-wrapping artifacts where words are duplicated at line breaks.
    E.g. 'building\\nbuilding' -> 'building', 'the\\nthe' -> 'the'
    """
    # Simple duplicate word at line break: word\nsame_word
    wrapped_re = re.compile(r'(\S{3,})\s*\n\1', re.MULTILINE)
    text = wrapped_re.sub(r'\1', text)
    # Also handle: partial word at end of line, full word starts next line
    # e.g. 'automat\nautomate' -> 'automate' (keep longer version)
    lines = text.split('\n')
    cleaned = []
    for i, line in enumerate(lines):
        if i > 0 and cleaned:
            prev_words = cleaned[-1].split()
            curr_words = line.split()
            if prev_words and curr_words:
                last_prev = prev_words[-1]
                first_curr = curr_words[0]
                # Same word duplicated
                if len(last_prev) >= 3 and last_prev == first_curr:
                    # Remove duplicate from current line
                    line = ' '.join(curr_words[1:]) if len(curr_words) > 1 else ''
                # Partial word: prev word is a prefix of current word
                elif len(last_prev) >= 3 and first_curr.startswith(last_prev):
                    # Keep the longer (complete) version
                    cleaned[-1] = ' '.join(prev_words[:-1] + [first_curr])
                    line = ' '.join(curr_words[1:]) if len(curr_words) > 1 else ''
        cleaned.append(line)
    return '\n'.join(cleaned)


# Consolidation prompts
PROFILE_PROMPT = """You are a memory consolidation system. Given a list of memories about a person, write a concise profile summary (2-3 sentences) that captures who they are, their key traits, preferences, and constraints.

IMPORTANT: Output ONLY the profile summary as plain text. No thinking, no analysis, no numbered steps. Just 2-3 sentences directly.

Memories:
{memories}"""

ACTIVE_STATE_PROMPT = """You are a memory consolidation system. Given a list of recent memories, write an active-state summary (2-3 sentences) about what this person is currently focused on, recently completed, and what's next.

IMPORTANT: Output ONLY the active-state summary as plain text. No thinking, no analysis, no numbered steps. Just 2-3 sentences directly.

Recent memories:
{memories}"""

REFLECTION_PROMPT = """You are a memory consolidation system. Given a list of recent memories, identify 1-3 patterns, lessons, or insights worth noting. Be specific and actionable, not generic.

IMPORTANT: Output ONLY a JSON array. No thinking, no analysis, no numbered steps. Just the JSON array directly.

Recent memories:
{memories}

Output format:
[
  {{"insight": "specific pattern or lesson learned", "confidence": 0.0-1.0}}
]

If nothing notable, output: []"""


def get_memories(conn, agent, hours=24):
    """Fetch recent memories for an agent."""
    cutoff = time.time() - (hours * 3600)
    rows = conn.execute("""
        SELECT id, type, content, subject, confidence, importance, durability, created_at
        FROM memories
        WHERE agent LIKE ?
          AND is_deleted = 0
          AND created_at > ?
        ORDER BY importance DESC, created_at DESC
    """, (agent, cutoff)).fetchall()

    if not rows:
        # Fall back to all memories if no recent ones
        rows = conn.execute("""
            SELECT id, type, content, subject, confidence, importance, durability, created_at
            FROM memories
            WHERE agent LIKE ?
              AND is_deleted = 0
            ORDER BY importance DESC, created_at DESC
            LIMIT 20
        """, (agent,)).fetchall()

    return rows


def get_all_memories_summary(conn, agent):
    """Get all memories grouped by type for profile generation."""
    rows = conn.execute("""
        SELECT type, content, confidence, importance
        FROM memories
        WHERE agent LIKE ?
          AND is_deleted = 0
        ORDER BY importance DESC, confidence DESC
    """, (agent,)).fetchall()

    by_type = {}
    for r in rows:
        t = r[0]
        if t not in by_type:
            by_type[t] = []
        by_type[t].append(r[1])

    lines = []
    for mtype, contents in by_type.items():
        for content in contents[:3]:
            lines.append(f"[{mtype}] {content}")

    return "\n".join(lines)


def format_recent_memories(rows):
    """Format recent memories for consolidation prompts."""
    lines = []
    for r in rows[:15]:
        lines.append(f"[{r[1]}] {r[2]}")
    return "\n".join(lines)


def call_ollama(prompt, model=DEFAULT_MODEL):
    """Call Ollama to generate text, stripping thinking blocks and wrap artifacts."""
    model_name = model.replace("ollama/", "")
    # Set wide COLUMNS to prevent terminal word-wrapping artifacts
    env = {**os.environ, 'COLUMNS': '9999', 'TERM': 'dumb'}
    try:
        result = subprocess.run(
            ["ollama", "run", model_name, prompt, "--nowordwrap", "--hidethinking"],
            capture_output=True, text=True, timeout=120, env=env
        )
        raw = result.stdout.strip()
        cleaned = strip_thinking(raw)
        cleaned = clean_wrapped_text(cleaned)
        if cleaned:
            return cleaned
        return raw if raw else None
    except subprocess.TimeoutExpired:
        print("⏳ Ollama call timed out (120s)")
        return None
    except Exception as e:
        print(f"❌ Ollama call failed: {e}")
        return None


def store_consolidation(conn, agent, summary_type, content, period_start=None, period_end=None):
    """Store a consolidation in the database."""
    conn.execute("""
        INSERT INTO consolidations (agent, summary_type, content, period_start, period_end)
        VALUES (?, ?, ?, ?, ?)
    """, (agent, summary_type, content, period_start, period_end))
    conn.commit()


def cleanup_old_consolidations(conn, agent, keep_daily=7, keep_weekly=4, keep_monthly=12):
    """Soft-delete old consolidations beyond retention limits."""
    now = time.time()

    daily = conn.execute("""
        SELECT id FROM consolidations
        WHERE agent = ? AND summary_type = 'daily' AND is_active = 1
        ORDER BY created_at DESC
    """, (agent,)).fetchall()

    if len(daily) > keep_daily:
        cutoff_id = daily[keep_daily - 1][0]
        conn.execute("""
            UPDATE consolidations SET is_active = 0
            WHERE agent = ? AND summary_type = 'daily'
            AND id < ? AND is_active = 1
        """, (agent, cutoff_id))

    conn.execute("""
        UPDATE consolidations SET is_active = 0
        WHERE agent = ? AND summary_type = 'weekly'
        AND created_at < ? AND is_active = 1
    """, (agent, now - 86400 * 7 * 4 * keep_weekly))

    conn.execute("""
        UPDATE consolidations SET is_active = 0
        WHERE agent = ? AND summary_type = 'monthly'
        AND created_at < ? AND is_active = 1
    """, (agent, now - 86400 * 30 * keep_monthly))

    conn.commit()


def update_memory_md(conn, agent):
    """Update MEMORY.md with the latest profile and active-state consolidations."""
    profile = conn.execute("""
        SELECT content FROM consolidations
        WHERE agent = ? AND summary_type = 'profile' AND is_active = 1
        ORDER BY created_at DESC LIMIT 1
    """, (agent,)).fetchone()

    active = conn.execute("""
        SELECT content FROM consolidations
        WHERE agent = ? AND summary_type = 'active_state' AND is_active = 1
        ORDER BY created_at DESC LIMIT 1
    """, (agent,)).fetchone()

    if not profile and not active:
        return

    if MEMORY_MD.exists():
        content = MEMORY_MD.read_text()
    else:
        content = ""

    # Build the summary block
    sb_header = "## Second Brain Summary"
    summary_lines = [sb_header, ""]

    if profile:
        profile_text = profile[0][:500].strip()
        summary_lines.append(f"**Profile:** {profile_text}")
    if active:
        active_text = active[0][:500].strip()
        summary_lines.append(f"**Active state:** {active_text}")

    summary_lines.append("")
    summary_block = "\n".join(summary_lines)

    # Replace existing section or append
    if sb_header in content:
        lines = content.split("\n")
        start_idx = None
        end_idx = None
        for i, line in enumerate(lines):
            if line.strip() == sb_header:
                start_idx = i
            elif start_idx is not None and line.startswith("## ") and i > start_idx:
                end_idx = i
                break

        if start_idx is not None:
            if end_idx is None:
                end_idx = len(lines)
            lines = lines[:start_idx] + summary_block.split("\n") + lines[end_idx:]
            content = "\n".join(lines)
    else:
        content = content.rstrip() + "\n\n" + summary_block

    MEMORY_MD.write_text(content)


def consolidate(agent, model=DEFAULT_MODEL, dry_run=False, force=False, hours=24):
    """Run full consolidation for an agent."""
    if not DB_PATH.exists():
        print("❌ Database not found at", DB_PATH)
        sys.exit(1)

    conn = sqlite3.connect(str(DB_PATH))
    now = time.time()
    period_start = now - (hours * 3600)

    # Check if we already consolidated recently (within 4 hours)
    if not force:
        recent = conn.execute("""
            SELECT created_at FROM consolidations
            WHERE agent = ? AND summary_type = 'daily' AND is_active = 1
            ORDER BY created_at DESC LIMIT 1
        """, (agent,)).fetchone()

        if recent and (now - recent[0]) < 14400:
            age_hours = (now - recent[0]) / 3600
            print(f"⏭️ Last consolidation was {age_hours:.1f}h ago. Skipping (min interval: 4h).")
            print("   Use --force to override.")
            conn.close()
            return

    # Fetch recent memories
    recent_rows = get_memories(conn, agent, hours=hours)
    if not recent_rows:
        print("⏭️ No memories to consolidate.")
        conn.close()
        return

    print(f"🧠 Consolidating {len(recent_rows)} recent memories for {agent}...")
    print()

    all_summary = get_all_memories_summary(conn, agent)
    recent_summary = format_recent_memories(recent_rows)

    results = {}

    # 1. Generate profile summary
    print("📝 Generating profile summary...")
    profile_prompt = PROFILE_PROMPT.format(memories=all_summary)
    if dry_run:
        print(f"   [DRY RUN] Would call Ollama with {len(all_summary)} chars")
    else:
        profile_text = call_ollama(profile_prompt, model)
        if profile_text:
            profile_text = profile_text[:500].strip()
            print(f"   ✅ {profile_text[:120]}...")
            results['profile'] = profile_text
        else:
            print("   ❌ Profile generation failed")

    # 2. Generate active-state summary
    print("📝 Generating active-state summary...")
    active_prompt = ACTIVE_STATE_PROMPT.format(memories=recent_summary)
    if dry_run:
        print(f"   [DRY RUN] Would call Ollama with {len(recent_summary)} chars")
    else:
        active_text = call_ollama(active_prompt, model)
        if active_text:
            active_text = active_text[:500].strip()
            print(f"   ✅ {active_text[:120]}...")
            results['active_state'] = active_text
        else:
            print("   ❌ Active-state generation failed")

    # 3. Generate reflections
    print("📝 Generating reflections...")
    reflection_prompt = REFLECTION_PROMPT.format(memories=recent_summary)
    if dry_run:
        print(f"   [DRY RUN] Would call Ollama with {len(recent_summary)} chars")
    else:
        reflection_text = call_ollama(reflection_prompt, model)
        if reflection_text:
            cleaned = reflection_text.replace("```json", "").replace("```", "").strip()
            try:
                reflections = json.loads(cleaned)
                if isinstance(reflections, list):
                    for r in reflections[:3]:
                        insight = r.get("insight", "")
                        conf = float(r.get("confidence", 0.7))
                        if insight:
                            print(f"   💡 {insight} (conf: {conf})")
                            try:
                                expires = now + 30 * 86400
                                conn.execute("""
                                    INSERT INTO memories (agent, type, content, subject, confidence, importance, durability, expires_at)
                                    VALUES (?, 'reflection', ?, ?, ?, 0.6, 'medium', ?)
                                    ON CONFLICT(agent, type, content) DO UPDATE SET
                                        confidence = MAX(confidence, excluded.confidence),
                                        last_accessed = strftime('%s','now')
                                """, (agent, insight, "consolidation reflection", conf, expires))
                            except Exception as e:
                                print(f"   ⚠️ Could not store reflection: {e}")
            except json.JSONDecodeError:
                print(f"   ⚠️ Could not parse reflections as JSON, storing as plain text")
                if reflection_text:
                    results['reflection'] = reflection_text[:500]
        else:
            print("   ❌ Reflection generation failed")

    # Store consolidations
    print()
    print("💾 Storing consolidations...")

    if dry_run:
        for key in results:
            print(f"   [DRY RUN] Would store {key} consolidation")
    else:
        if 'profile' in results:
            store_consolidation(conn, agent, 'profile', results['profile'], period_start, now)
            store_consolidation(conn, agent, 'daily', results['profile'], period_start, now)
            print(f"   ✅ Profile stored")

        if 'active_state' in results:
            store_consolidation(conn, agent, 'active_state', results['active_state'], period_start, now)
            print(f"   ✅ Active state stored")

        if 'reflection' in results and isinstance(results['reflection'], str):
            store_consolidation(conn, agent, 'reflection', results['reflection'], period_start, now)
            print(f"   ✅ Reflections stored")

        cleanup_old_consolidations(conn, agent)
        print("   🧹 Old consolidations cleaned up")

        conn.commit()

        try:
            update_memory_md(conn, agent)
            print("   📝 MEMORY.md updated with latest summary")
        except Exception as e:
            print(f"   ⚠️ Could not update MEMORY.md: {e}")

    conn.close()
    print()
    print("✅ Consolidation complete!")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Second Brain Consolidation")
    parser.add_argument("agent", help="Agent name (e.g. myagent, assistant, bot)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would happen without calling Ollama")
    parser.add_argument("--force", action="store_true", help="Force consolidation even if recently run")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model (default: {DEFAULT_MODEL})")
    parser.add_argument("--hours", type=int, default=24, help="Look back period in hours (default: 24)")

    args = parser.parse_args()
    consolidate(args.agent, model=args.model, dry_run=args.dry_run, force=args.force, hours=args.hours)
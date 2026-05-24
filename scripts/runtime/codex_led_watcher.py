#!/usr/bin/env python3
"""Watch Codex logs and switch the LED to working mode when a turn starts."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CODEX_HOME = Path.home() / ".codex"
DEFAULT_DB = CODEX_HOME / "logs_2.sqlite"
DEFAULT_STATE = ROOT / "led-watcher-state.json"
DEFAULT_LOG = ROOT / "logs" / "led-watcher.log"
SUBMISSION_RE = re.compile(r'submission\.id="([^"]+)"')


def extract_submission_id(body: str | None) -> str | None:
    if not body or 'codex.op="user_input"' not in body or "submission_dispatch" not in body:
        return None
    match = SUBMISSION_RE.search(body)
    if not match:
        return None
    return match.group(1)


def select_new_submissions(rows: list[tuple[int, str | None]], seen: set[str]) -> list[tuple[int, str]]:
    selected: list[tuple[int, str]] = []
    local_seen = set(seen)
    for row_id, body in rows:
        submission_id = extract_submission_id(body)
        if not submission_id or submission_id in local_seen:
            continue
        selected.append((row_id, submission_id))
        local_seen.add(submission_id)
    return selected


def load_state(path: Path) -> dict:
    if not path.is_file():
        return {"last_id": 0, "seen": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"last_id": 0, "seen": []}
    return {
        "last_id": int(data.get("last_id", 0)),
        "seen": list(data.get("seen", []))[-200:],
    }


def save_state(path: Path, last_id: int, seen: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"last_id": last_id, "seen": list(seen)[-200:]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def fetch_rows(db_path: Path, last_id: int) -> list[tuple[int, str | None]]:
    query = """
        SELECT id, feedback_log_body
        FROM logs
        WHERE id > ?
          AND feedback_log_body LIKE '%submission_dispatch%'
          AND feedback_log_body LIKE '%codex.op="user_input"%'
        ORDER BY id ASC
        LIMIT 500
    """
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1)
    try:
        return list(connection.execute(query, (last_id,)))
    finally:
        connection.close()


def append_log(path: Path, message: str) -> None:
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def run_led_script(script_name: str, log_path: Path) -> None:
    command = [str(ROOT / script_name)]
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    output = result.stdout.strip()
    append_log(log_path, f"{script_name} exit={result.returncode}{': ' + output if output else ''}")


def run_once(db_path: Path, state_path: Path, log_path: Path) -> bool:
    state = load_state(state_path)
    last_id = int(state["last_id"])
    seen = set(state["seen"])
    rows = fetch_rows(db_path, last_id)
    if not rows:
        return False

    selected = select_new_submissions(rows, seen)
    max_id = max(row_id for row_id, _body in rows)
    triggered = False
    for _row_id, submission_id in selected:
        seen.add(submission_id)
        append_log(log_path, f"new turn {submission_id}")
        run_led_script("led-working", log_path)
        triggered = True
    save_state(state_path, max_id, seen)
    return triggered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trigger ELK-BLEDOB working mode when Codex starts a new turn.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)

    if args.once:
        return 0 if run_once(args.db, args.state, args.log) else 1

    append_log(args.log, "watcher started")
    while True:
        try:
            run_once(args.db, args.state, args.log)
        except Exception as exc:
            append_log(args.log, f"error: {exc}")
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())

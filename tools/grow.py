"""GitHub Actions entry point: review one opened Issue and plant a tree.

Reads only the Issue body and creation timestamp. The Issue author is never
read or stored, so the repository contains no personal information.
"""

from __future__ import annotations

import json
import os
import sys

from rules import format_rejection, parse_issue_body, validate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUBMISSIONS = os.path.join(ROOT, "submissions.json")


def emit(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            if "\n" in value:
                marker = "GFOUT_" + key.upper()
                fh.write(f"{key}<<{marker}\n{value}\n{marker}\n")
            else:
                fh.write(f"{key}={value}\n")


def load_store() -> dict:
    if not os.path.exists(SUBMISSIONS):
        return {"version": 1, "trees": []}
    with open(SUBMISSIONS, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and isinstance(data.get("trees"), list):
        return data
    raise ValueError("submissions.json must be an object with a 'trees' array")


def main() -> int:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not event_path or not os.path.exists(event_path):
        print("GITHUB_EVENT_PATH is missing", file=sys.stderr)
        return 1
    with open(event_path, "r", encoding="utf-8") as fh:
        event = json.load(fh)
    issue = event.get("issue") or {}
    issue_number = issue.get("number")
    if not isinstance(issue_number, int):
        print("Issue number is missing", file=sys.stderr)
        return 1

    parsed = parse_issue_body(issue.get("body") or "")
    store = load_store()
    trees = store["trees"]

    for existing in trees:
        if existing.get("issue") == issue_number:
            emit("status", "duplicate")
            emit("files_changed", "false")
            emit("tree_id", str(existing.get("id", "")))
            emit("comment", f"该 Issue 已入库，对应编号 {existing.get('id')}，不重复种下。")
            return 0

    accepted, _rule_ids, reasons = validate(
        parsed["sentence"], parsed["color"], parsed["name"]
    )
    if not accepted:
        emit("status", "rejected")
        emit("files_changed", "false")
        emit("tree_id", "")
        emit("comment", format_rejection(reasons, parsed["missing"]))
        return 0

    next_id = max([int(t.get("id", 0)) for t in trees] + [0]) + 1
    created_at = issue.get("created_at") or event.get("repository", {}).get("pushed_at") or ""
    trees.append({
        "id": next_id,
        "issue": issue_number,
        "text": parsed["sentence"],
        "color": parsed["color"],
        "name": parsed["name"],
        "created_at": created_at,
    })
    with open(SUBMISSIONS, "w", encoding="utf-8") as fh:
        json.dump(store, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    emit("status", "accepted")
    emit("files_changed", "true")
    emit("tree_id", str(next_id))
    emit("comment", f"已种下，编号 {next_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

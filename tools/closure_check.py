"""Local end-to-end closure check of the GitHub Actions logic + frontend.

Not a substitute for a live GitHub Actions run; it exercises tools/grow.py with
GitHub-formatted event payloads and verifies that the planted tree appears in
the rendered index.html via headless Edge.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROW = os.path.join(ROOT, "tools", "grow.py")
INDEX = os.path.join(ROOT, "index.html")
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def run_grow(event: dict) -> dict:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as ef:
        json.dump(event, ef, ensure_ascii=False)
        event_path = ef.name
    out_path = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False).name
    try:
        env = dict(os.environ, GITHUB_EVENT_PATH=event_path, GITHUB_OUTPUT=out_path)
        proc = subprocess.run([sys.executable, GROW], env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        lines = open(out_path, encoding="utf-8").read().splitlines()
        out = {}
        i = 0
        while i < len(lines):
            line = lines[i]
            if "<<" in line:
                key, marker = line.split("<<", 1)
                buf = []
                i += 1
                while i < len(lines) and lines[i] != marker:
                    buf.append(lines[i])
                    i += 1
                out[key] = "\n".join(buf)
            elif "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
            i += 1
        return out
    finally:
        os.unlink(event_path)
        os.unlink(out_path)


def issue_body(sentence: str, color: str, name: str) -> str:
    return f"### 一句话\n\n{sentence}\n\n### 颜色\n\n{color}\n\n### 词\n\n{name}"


def main() -> int:
    submissions = os.path.join(ROOT, "submissions.json")
    backup = open(submissions, "rb").read()
    results = []
    try:
        with open(submissions, "w", encoding="utf-8") as fh:
            fh.write('{\n  "version": 1,\n  "trees": []\n}\n')

        good = {"issue": {"number": 101, "body": issue_body("晚风把路灯吹得很轻", "松绿", "晚风"),
                          "created_at": "2026-12-30T04:10:00Z"}}
        bad = {"issue": {"number": 102, "body": issue_body("免费领取 https://example.com 加微信", "松绿", "福利"),
                         "created_at": "2026-12-30T04:11:00Z"}}
        dup = dict(good)

        a = run_grow(good)
        results.append(("accept", a["status"] == "accepted" and a["comment"] == "已种下，编号 1"))
        b = run_grow(bad)
        results.append(("reject", b["status"] == "rejected" and "R09" in b["comment"] and "R14" in b["comment"]))
        c = run_grow(dup)
        results.append(("dedup", c["status"] == "duplicate" and c["files_changed"] == "false"))

        data = json.load(open(submissions, encoding="utf-8"))
        results.append(("store", len(data["trees"]) == 1 and set(data["trees"][0].keys()) ==
                        {"id", "issue", "text", "color", "name", "created_at"}))

        edge = next((p for p in EDGE_CANDIDATES if os.path.exists(p)), None)
        if edge:
            dom = subprocess.run([
                edge, "--headless=new", "--disable-gpu", "--allow-file-access-from-files",
                "--virtual-time-budget=3000", "--dump-dom", "file:///" + INDEX.replace("\\", "/")
            ], capture_output=True, text=True).stdout
            results.append(("render", 'id="stat-count">1' in dom and 'data-id="1"' in dom))
        else:
            results.append(("render", False))
    finally:
        with open(submissions, "wb") as fh:
            fh.write(backup)

    for name, ok in results:
        print(f"  {name}: {'PASS' if ok else 'FAIL'}")
    print("CLOSURE:", "ALL PASS" if all(ok for _, ok in results) else "FAIL")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

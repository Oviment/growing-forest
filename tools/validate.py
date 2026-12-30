"""Validation suite for growing-forest.

Checks:
  1. Hash stability: 20 repeated computations give identical position and shape.
  2. 1000 simulated submissions: no overlap, all inside canvas and own cell,
     plus exact Python/JavaScript layout parity in headless Edge.
  3. >= 30 moderation rules; 20 malicious samples all rejected with reasons.
  4. 20 benign samples all accepted.
  5. Frontend frame rate with 1000 trees >= 30 fps (real headless browser).
"""

from __future__ import annotations

import datetime
import json
import math
import os
import subprocess
import sys
import tempfile

from layout import (
    ALLOWED_COLORS, BAND_STEP, CANVAS_H, CANVAS_W, CAPACITY, COLS, MARGIN_X,
    PERSPECTIVE, SLOT_W, bbox, place_all, preferred_cell, shape,
)
from rules import RULES, validate
from samples import BENIGN, MALICIOUS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLORS = list(ALLOWED_COLORS.keys())
NAMES = ["晚风", "晨雾", "旧信", "石阶", "沉默", "热茶", "夜航", "半糖"]


def synthetic(n: int = 1000) -> list[dict]:
    base = datetime.datetime(2026, 1, 1, 0, 0, 0)
    return [{
        "id": i + 1,
        "issue": i + 1,
        "text": f"第{i + 1}个黄昏，风从旧窗台轻轻走过",
        "color": COLORS[i % 8],
        "name": NAMES[i % 8],
        "created_at": (base + datetime.timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    } for i in range(n)]


def check_stability() -> bool:
    sample = BENIGN[0][0]
    runs = [{"preferred": preferred_cell(sample), "shape": shape(sample),
             "placed": place_all([{"id": 1, "issue": 1, "text": sample, "color": "松绿", "name": "晚风", "created_at": ""}])[0]}
            for _ in range(20)]
    ok = all(r == runs[0] for r in runs)
    print(f"[1] 哈希稳定性 20 次：{'PASS' if ok else 'FAIL'} | position=({runs[0]['placed']['x']}, {runs[0]['placed']['y']}) cell=({runs[0]['placed']['band']}, {runs[0]['placed']['col']})")
    return ok


def check_layout(items: list[dict]) -> tuple[bool, list[dict]]:
    placed = place_all(items)
    cells = set()
    boxes = []
    problems = []
    for t in placed:
        key = (t["page"], t["band"], t["col"])
        if key in cells:
            problems.append(f"duplicate cell {key} for id {t['id']}")
        cells.add(key)
        assert 34 <= t["trunk"] <= 52 and 2 <= t["layers"] <= 4 and 18 <= t["angle"] <= 34
        assert 16 <= t["halfCrown"] <= 24 and t["scale"] in PERSPECTIVE
        x0, y0, x1, y1 = bbox(t)
        left = MARGIN_X + t["col"] * SLOT_W
        right = left + SLOT_W
        top = t["y"] - BAND_STEP
        if not (0 <= x0 and x1 <= CANVAS_W and 0 <= y0 and y1 <= CANVAS_H):
            problems.append(f"outside canvas: id {t['id']} {bbox(t)}")
        if not (left <= x0 and x1 <= right and top <= y0 and y1 <= t["y"]):
            problems.append(f"outside slot: id {t['id']} bbox={bbox(t)} slot=({left},{right})")
        boxes.append((t["page"], x0, y0, x1, y1, t["id"]))
    by_page: dict[int, list] = {}
    for page, x0, y0, x1, y1, tid in boxes:
        by_page.setdefault(page, []).append((x0, y0, x1, y1, tid))
    for page, group in by_page.items():
        for i in range(len(group)):
            ax0, ay0, ax1, ay1, aid = group[i]
            for j in range(i + 1, len(group)):
                bx0, by0, bx1, by1, bid = group[j]
                if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                    problems.append(f"overlap on page {page}: id {aid} and id {bid}")
                    break
            if len(problems) >= 10:
                break
    ok = (len(problems) == 0 and len(cells) == len(items))
    print(f"[2] 1000 条布局：{'PASS' if ok else 'FAIL'} | cells={len(cells)}/{len(items)} pages={max(t['page'] for t in placed) + 1} problems={len(problems)}")
    for p in problems[:5]:
        print("    " + p)
    return ok, placed


def check_rules() -> bool:
    rule_ok = len(RULES) >= 30
    mal_reject = sum(1 for s, c, n in MALICIOUS if not validate(s, c, n)[0])
    mal_reason = all(
        len(validate(s, c, n)[2]) > 0 and all("不符合规定" not in r for r in validate(s, c, n)[2])
        for s, c, n in MALICIOUS
    )
    ben_ok = sum(1 for s, c, n in BENIGN if validate(s, c, n)[0])
    ok = rule_ok and mal_reject == len(MALICIOUS) == 20 and mal_reason and ben_ok == len(BENIGN) == 20
    print(f"[3] 规则表与恶意样本：{'PASS' if rule_ok and mal_reject == 20 and mal_reason else 'FAIL'} | rules={len(RULES)} malicious_rejected={mal_reject}/20 specific_reasons={mal_reason}")
    print(f"[4] 正常样本：{'PASS' if ben_ok == 20 else 'FAIL'} | benign_accepted={ben_ok}/20")
    for s, c, n in MALICIOUS:
        if validate(s, c, n)[0]:
            print("    MISSED:", s, c, n)
    for s, c, n in BENIGN:
        ok_b, ids, _ = validate(s, c, n)
        if not ok_b:
            print("    FALSE POSITIVE:", s, c, n, ids)
    return ok


def check_fps(items: list[dict], py_placed: list[dict]) -> bool:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as fh:
        json.dump({"version": 1, "trees": items}, fh, ensure_ascii=False)
        path = fh.name
    try:
        proc = subprocess.run(
            ["node", os.path.join(ROOT, "tools", "measure_fps.mjs"), path],
            capture_output=True, text=True, timeout=180
        )
        if proc.returncode != 0:
            print("[5] 1000 棵帧率：FAIL | " + (proc.stdout.strip() or proc.stderr.strip()))
            return False
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        if "error" in data:
            print("[5] 1000 棵帧率：FAIL | " + data["error"])
            return False
        fps = data["fps"]
        parity = True
        for a, b in zip(py_placed, data["layout"]):
            for key in ("id", "page", "band", "col", "cell", "trunk", "layers", "angle", "halfCrown", "xJitter", "lean", "variant", "totalHeight"):
                if a[key] != b[key]:
                    parity = False
                    print(f"    PARITY MISMATCH id={a['id']} {key}: py={a[key]} js={b[key]}")
                    break
            for key in ("x", "y", "scale"):
                if not math.isclose(a[key], b[key], rel_tol=0, abs_tol=1e-9):
                    parity = False
                    print(f"    PARITY MISMATCH id={a['id']} {key}: py={a[key]} js={b[key]}")
                    break
            if a["colorHex"] != b["colorHex"]:
                parity = False
                print(f"    COLOR MISMATCH id={a['id']}: py={a['colorHex']} js={b['colorHex']}")
            if not parity:
                break
        ok = fps >= 30 and parity and data["domNodes"] <= CAPACITY
        print(f"[5] 1000 棵帧率：{'PASS' if ok else 'FAIL'} | fps={fps:.1f} frames={data['frames']} seconds={data['seconds']:.2f} dom_trees={data['domNodes']} py_js_parity={parity}")
        return ok
    finally:
        os.unlink(path)


def main() -> int:
    items = synthetic(1000)
    results = [check_stability()]
    layout_ok, placed = check_layout(items)
    results.append(layout_ok)
    results.append(check_rules())
    results.append(check_fps(items, placed))
    print("TOTAL:", "ALL PASS" if all(results) else "FAILURES PRESENT")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

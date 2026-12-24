"""Checks the two sample files agree, without a database: python seeds/level5_sample/check_sample.py"""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def breakdown() -> list[tuple[str, str, str, list[str]]]:
    """(level-2 code, level-3 name, level-4 name, its level-5 steps), in file order."""
    out, area, group = [], None, None
    for line in (HERE / "breakdown.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            area, group = line[3:].split(" ", 1)
        elif line and not line.startswith("#"):
            name, steps = line.split(": ", 1)
            out.append((area, group, name, [s.strip() for s in steps.split("|")]))
    return out


if __name__ == "__main__":
    source = json.loads((HERE / "source.json").read_text(encoding="utf-8"))
    rows = breakdown()
    want = [(f["parent"], s["name"]) for f in source["flows"] for s in f["steps"]]
    steps = [s for r in rows for s in r[3]]
    print("level 3:", len({r[:2] for r in rows}), "level 4:", len(rows), "level 5:", len(steps))
    print("level 4 matches the source, in order:", [(r[0], r[2]) for r in rows] == want)
    print("level 4 without exactly 3 steps:", [r[2] for r in rows if len(r[3]) != 3])
    print("repeated step names:", [n for n, c in Counter(steps).items() if c > 1])

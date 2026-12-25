"""Reads breakdown.txt, and checks that it agrees with source.json, without a database:
python seeds/level5_sample/check_sample.py"""
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).parent
END = "END"


@dataclass
class Level4:
    area: str                                                                   # level-2 code
    group: str                                                                  # level-3 name
    name: str
    steps: list[str]
    decisions: dict[str, tuple[str, list[tuple[str, str | None]]]] = field(default_factory=dict)
    uses: dict[str, list[str]] = field(default_factory=dict)
    triggers: dict[str, dict] = field(default_factory=dict)
    done_by: dict[str, str] = field(default_factory=dict)
    publishes: str = ""

    def __post_init__(self):
        self.publishes = self.publishes or self.steps[-1]

    @property
    def is_plain(self) -> bool:
        """One record passed along is enough; a longer or branching one needs a record per step to stand in order."""
        return len(self.steps) <= 3 and not self.decisions and not self.uses

    def reads(self, step: str) -> list[str]:
        """The steps whose records this one uses: those named; those that decide to come here from before it; or else
        the one before it. A case that leads back carries no record."""
        at = self.steps.index(step)
        deciders = [s for s, (_, cases) in self.decisions.items()
                    if self.steps.index(s) < at and step in [to for _, to in cases]]
        if step in self.uses:
            return list(dict.fromkeys(deciders + self.uses[step]))
        return deciders or self.steps[max(at - 1, 0):at]


def _names(text: str) -> list[str]:
    return [s.strip() for s in text.split(",") if s.strip()]


def breakdown() -> list[Level4]:
    """Every level-4 process with its steps and what the lines under it say, in file order."""
    out, area, group = [], None, None
    for line in (HERE / "breakdown.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            area, group = line[3:].split(" ", 1)
        elif line.startswith("  "):
            mark, text = line.strip().split(" ", 1)
            last, (name, _, rest) = out[-1], text.partition(":")
            if mark == "?":
                question, answers = rest.split("::")
                cases = [tuple(x.strip() for x in a.split(" > ")) for a in answers.split("|")]
                last.decisions[name] = (question.strip(), [(a, None if to == END else to) for a, to in cases])
            elif mark == "<":
                last.uses[name] = _names(rest)
            elif mark == "!":
                kind, trigger = rest.strip().split(" ", 1)
                last.triggers[name] = {"name": trigger, "kind": kind}
            elif mark == "@":
                last.done_by.update({s: name for s in _names(rest)})
            elif mark == "*":
                last.publishes = name
            else:
                raise ValueError(f"breakdown.txt: unknown mark in {line!r}")
        elif line and not line.startswith("#"):
            name, steps = line.split(": ", 1)
            out.append(Level4(area, group, name, [s.strip() for s in steps.split("|")]))
    return out


def problems(source: dict, rows: list[Level4]) -> list[str]:
    everywhere = Counter(s for r in rows for s in r.steps)
    codes = {x["code"] for kind in ("units", "roles", "systems") for x in source[kind]}
    out = [f"step name used twice: {n}" for n, c in everywhere.items() if c > 1]
    if [(r.area, r.name) for r in rows] != [(f["parent"], s["name"]) for f in source["flows"] for s in f["steps"]]:
        out.append("level 4 does not match source.json, in order")
    for r in rows:
        own = [*r.decisions, *r.uses, *r.triggers, *r.done_by, r.publishes, *(s for u in r.uses.values() for s in u)]
        out += [f"{r.name}: no step called {s}" for s in own if s not in r.steps]
        out += [f"{r.name}: unknown code {c}" for c in r.done_by.values() if c not in codes]
        for step, (_, cases) in r.decisions.items():
            out += [f"{r.name}: {step} leads to unknown {to}" for _, to in cases
                    if to and (to not in everywhere or to == step)]
            if len({a.lower() for a, _ in cases}) != len(cases) or len(cases) < 2:
                out.append(f"{r.name}: the cases of {step} are too few or repeat")
    return out


def summary(rows: list[Level4]) -> dict:
    kinds = Counter()
    for r in rows:
        for step, (_, cases) in r.decisions.items():
            at = r.steps.index(step)
            kinds["two cases" if len(cases) == 2 else "three or more cases"] += 1
            kinds["with a case that leads back"] += any(to in r.steps[:at] for _, to in cases)
            kinds["with an 'Ends here'"] += any(to is None for _, to in cases)
            kinds["with a case into another diagram"] += any(to and to not in r.steps for _, to in cases)
    return {"level 3": len({(r.area, r.group) for r in rows}), "level 4": len(rows),
            "level 5": sum(len(r.steps) for r in rows),
            "level 4 by number of steps": dict(sorted(Counter(len(r.steps) for r in rows).items())),
            "conditions": sum(len(r.decisions) for r in rows), **kinds}


if __name__ == "__main__":
    ROWS = breakdown()
    for what, figure in summary(ROWS).items():
        print(f"{what}: {figure}")
    WRONG = problems(json.loads((HERE / "source.json").read_text(encoding="utf-8")), ROWS)
    print("\n".join(WRONG) or "no problem found")
    sys.exit(bool(WRONG))

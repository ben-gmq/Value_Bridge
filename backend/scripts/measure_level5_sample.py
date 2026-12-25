"""Speed and consistency of the level-5 sample, in a TEST COPY only: it freezes a baseline in each project, for good.
    ./venv/bin/python scripts/measure_level5_sample.py --api http://localhost:8121 --login <test copy>/login.txt --out <file.json>
In one run: loads the three projects (84 processes at level 3, 84 at level 5, 336 at level 5), loads them again to prove
nothing changes, times the reads behind the main screens, checks that the screens agree with each other and with
the sample files, and freezes one baseline per project that has none. Refuses the demo's own API port."""
import argparse
import json
import statistics
import time
from pathlib import Path
from urllib.parse import urlsplit

from load_level5_sample import INTERFACES, PROJECTS, Api, load, make_plan, source

DEMO_PORT = 8111
RUNS = 7
LISTS = ("bfc-tree", "business-requirements", "function-requirements", "data-entities", "external-entities",
         "process-triggers", "applications", "org-units", "org-roles")


def reads(pid: int, tree: list[dict]) -> dict[str, str]:
    top = next(n for n in tree if n["hier_code"] == "02")
    parents = {n["parent_bfc_node_id"] for n in tree if n["is_process"]}
    small = next(n for n in tree if n["bfc_node_id"] in parents)
    p = f"projects/{pid}"
    return {"Project dashboard": f"{p}/scope-summary", "Function chart": f"{p}/bfc-tree",
            "Requirements list": f"{p}/business-requirements", "Function requirements list": f"{p}/function-requirements",
            "Data list": f"{p}/data-entities", "Data diagram, whole project": f"{p}/erd",
            "One flow diagram": f"bfc-nodes/{small['bfc_node_id']}/dfd",
            "Flow diagram of all Production Management": f"bfc-nodes/{top['bfc_node_id']}/dfd",
            "Process completeness": f"{p}/process-completeness", "Traceability report": f"{p}/traceability",
            "Coverage report": f"{p}/coverage", "Interface list": f"{p}/interfaces", "Control panel": f"{p}/control-panel",
            "Volume summary": f"{p}/volume-summary", "Organisation impact": f"{p}/org-impact",
            "Master data report": f"{p}/master-data", "Baseline check before a freeze": f"{p}/baselines/next",
            "Excel: functions": f"{p}/bulk/business-functions/export",
            "Excel: requirements": f"{p}/bulk/business-requirements/export",
            "Excel: function requirements": f"{p}/bulk/function-requirements/export"}


def timed(api: Api, path: str) -> dict:
    ms, size = [], 0
    for _ in range(RUNS):
        start = time.perf_counter()
        size = len(api.call("GET", path).content)
        ms.append((time.perf_counter() - start) * 1000)
    return {"first_ms": round(ms[0]), "median_ms": round(statistics.median(ms)), "max_ms": round(max(ms)),
            "kb": round(size / 1024)}


def snapshot(api: Api, pid: int) -> dict:
    return {name: api.get(f"projects/{pid}/{name}") for name in LISTS}


def flow_differences(api: Api, plan, by_code: dict[str, dict], entities: dict[str, str]) -> list[str]:
    """Every flow read back as a file and compared, step by step, with what the sample files say."""
    out = []
    for parent, (parties, steps) in plan.flows.items():
        got = api.get(f"bfc-nodes/{by_code[parent]['bfc_node_id']}/process-flow-json")
        names = {p["key"]: p["name"] for p in got["external_entities"]}
        wanted_names = {p["key"]: p["name"] for p in parties}
        if [s["name"] for s in got["steps"]] != [s["name"] for s in steps]:
            out.append(f"{parent}: other steps or another order")
            continue
        for have, want in zip(got["steps"], steps):
            carried = {d: {f["data_entity"] for f in want.get("external_flows", [])
                           if f["direction"] == d and f.get("data_entity")} for d in "IO"}
            pairs = {
                "inputs": ({entities[n] for n in have["inputs"]}, set(want.get("inputs", [])) | carried["I"]),
                "outputs": ({entities[n] for n in have["outputs"]}, set(want.get("outputs", [])) | carried["O"]),
                "triggers": ({t["name"] for t in have["triggers"]}, {t["name"] for t in want.get("triggers", [])}),
                "performer": (have["performer"], want["performer"]),
                "outside flows": (
                    {(names[f["external"]], f["direction"], entities.get(f["data_entity"])) for f in have["external_flows"]},
                    {(wanted_names[f["external"]], f["direction"], f.get("data_entity"))
                     for f in want.get("external_flows", [])})}
            out += [f"{parent} {want['name']}: {what} differ" for what, (a, b) in pairs.items() if a != b]
    return out


def condition_differences(api: Api, plan, steps: list[dict]) -> list[str]:
    """Every process's condition read back and compared; one that should have none is compared too."""
    out = []
    for n in steps:
        got = api.get(f"bfc-nodes/{n['bfc_node_id']}/decision")
        have = (got["question"], [(c["case_label"], c["next_node"] and c["next_node"]["node_name"]) for c in got["cases"]])
        if have != plan.decisions.get(n["node_name"], (None, [])):
            out.append(f"{n['hier_code']} {n['node_name']}: {have}")
    return out


def checks(api: Api, code: str, pid: int, snap: dict) -> dict[str, tuple[bool, object]]:
    """Each check: did it hold, and the figure or the first differences behind it."""
    plan = make_plan(code, source())
    tree, brs, frs = snap["bfc-tree"], snap["business-requirements"], snap["function-requirements"]
    steps = [n for n in tree if n["is_process"]]
    by_code = {n["hier_code"]: n for n in tree}
    level = 3 if code == "SMT3" else 5
    count = len(plan.steps())
    per_level = [sum(n["level_no"] == lv for n in tree) for lv in range(1, 6)]
    summary = api.get(f"projects/{pid}/scope-summary")
    totals, areas = summary["totals"], summary["areas"]
    gate = api.get(f"projects/{pid}/baselines/next")
    trace = api.get(f"projects/{pid}/traceability")
    rows = [r for g in trace["groups"] or [] for r in g["rows"]]
    entities = {e["de_number"]: e["de_name"] for e in snap["data-entities"]}
    lights = [n["hier_code"] for n in steps if n["dfd_light"] != "READY"]
    stated = {k: v for k, v in gate["errors"].items() if v} | {k: v for k, v in gate["freeze_blocking"].items() if v}
    warned = {k: len(v) for k, v in gate["warnings"].items() if v}
    diffs = flow_differences(api, plan, by_code, entities)
    other = condition_differences(api, plan, steps)
    out = {
        f"{count} processes, all at level {level}": (
            len(steps) == count and all(n["level_no"] == level for n in steps), per_level),
        "dashboard levels equal the chart": ([sum(a["levels"][i] for a in areas) for i in range(5)] == per_level,
                                             [a["levels"] for a in areas]),
        "one requirement per process, each with text": (
            sorted(b["bfc_node_id"] for b in brs) == sorted(n["bfc_node_id"] for n in steps)
            and all(b["br_statement"] for b in brs), len(brs)),
        "dashboard totals equal the lists": (
            (totals["processes"], totals["brs"], totals["frs"], totals["confirmed"], totals["with_fr"],
             totals["with_system"], totals["frs_without_br"])
            == (len(steps), len(brs), len(frs), sum(b["status_code"] == "CONFIRMED" for b in brs), count, count, 0),
            {k: totals[k] for k in ("processes", "brs", "frs", "confirmed", "with_fr", "with_system")}),
        "function requirements: one per process and the interfaces": (len(frs) == count + len(INTERFACES), len(frs)),
        "traceability lists every function requirement and requirement": (
            {r["fr_id"] for r in rows} == {f["fr_id"] for f in frs} and {r["br_id"] for r in rows} ==
            {b["br_id"] for b in brs} and not trace["untraced"], len(rows)),
        "numbers are unique": (len({b["br_number"] for b in brs}) == len(brs) and len({f["fr_number"] for f in frs})
                               == len(frs) and len(entities) == len(snap["data-entities"]), None),
        "data entities and fields equal the sample": (
            len(entities) == len(plan.entities)
            and sum(e["live_field_count"] for e in snap["data-entities"]) == len(plan.fields),
            [len(entities), sum(e["live_field_count"] for e in snap["data-entities"])]),
        "every condition equals the sample file": (not other, other[:10] or len(plan.decisions)),
        "every flow equals the sample file": (not diffs, diffs[:10] or len(plan.flows)),
        "every process light is ready": (not lights, lights[:20]),
        "nothing refuses a freeze": (not stated, {k: [len(v), v[:3]] for k, v in stated.items()}),
        "no warning before a freeze": (not warned, warned),
    }
    return out


def freeze(api: Api, pid: int, runs: dict, held: dict) -> None:
    """One baseline per project; its counts must equal the live figures and a comparison with live must be empty."""
    existing = api.get(f"projects/{pid}/baselines")
    if not existing:
        gate = api.get(f"projects/{pid}/baselines/next")
        if any(gate["errors"].values()) or any(gate["freeze_blocking"].values()):
            held["a baseline can be frozen"] = (False, "refused: see 'nothing refuses a freeze'")
            return
        start = time.perf_counter()
        existing = [api.post(f"projects/{pid}/baselines/freeze", {
            "note": "SAMPLE. Speed test in a test copy.", "confirm_text": gate["confirm_text"],
            "preview_digest": gate["preview_digest"]})["baseline"]]
        runs["Freeze a baseline (once)"] = {"first_ms": round((time.perf_counter() - start) * 1000)}
    bid = existing[0]["baseline_id"]
    runs["Open a baseline"] = timed(api, f"baselines/{bid}")
    runs["Compare a baseline with live"] = timed(api, f"projects/{pid}/baselines/diff?from={bid}&to=live")
    frozen = api.get(f"baselines/{bid}")
    live = api.get(f"projects/{pid}/baselines/next")["counts_by_entity"]
    other = {t: [frozen["counts"].get(t), n] for t, n in live.items() if frozen["counts"].get(t) != n}
    diff = api.get(f"projects/{pid}/baselines/diff?from={bid}&to=live")
    changed = {t: len(e["rows"]) for t, e in diff["entities"].items() if e["rows"]}
    held["the baseline is intact"] = (frozen["intact"], None)
    held["the baseline holds every live row"] = (not other, other)
    held["comparing it with live shows no change"] = (not changed, changed)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--api", required=True)
    ap.add_argument("--login", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    if urlsplit(args.api).port in (None, DEMO_PORT):
        raise SystemExit("Refusing: this freezes baselines for good. Point it at a test copy, not the demo.")
    api = Api(args.api, args.login)
    result = {"api": args.api, "runs_per_read": RUNS, "projects": {}}
    for code in PROJECTS:
        pid, took = load(api, code)
        before = snapshot(api, pid)
        load(api, code)
        same = snapshot(api, pid) == before
        runs = {name: timed(api, path) for name, path in reads(pid, before["bfc-tree"]).items()}
        held = {"loading it again changes nothing": (same, None), **checks(api, code, pid, before)}
        freeze(api, pid, runs, held)
        result["projects"][code] = {"project_id": pid, "load_seconds": took, "reads": runs,
                                    "checks": {k: {"held": bool(ok), "detail": d} for k, (ok, d) in held.items()}}
        args.out.parent.mkdir(parents=True, exist_ok=True)      # kept after each project, so a fault loses nothing
        args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    done = result["projects"]
    print(f"\nmilliseconds, median of {RUNS} (first)" + "".join(f"{c:>16}" for c in done))
    for name in dict.fromkeys(n for p in done.values() for n in p["reads"]):
        cells = [p["reads"].get(name, {}) for p in done.values()]
        print(f"{name:<44}" + "".join(f"{c.get('median_ms', '-')} ({c.get('first_ms', '-')})".rjust(16) for c in cells))
    for code, p in done.items():
        print(f"\n{code}: load {sum(p['load_seconds'].values()):.1f} s {p['load_seconds']}")
        for name, c in p["checks"].items():
            print(f"  {'ok  ' if c['held'] else 'FAIL'} {name}: {json.dumps(c['detail'], ensure_ascii=False)[:400]}")


if __name__ == "__main__":
    main()

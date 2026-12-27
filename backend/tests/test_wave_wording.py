import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
I18N = ROOT / "frontend" / "src" / "i18n"
PHASE = re.compile(r"phase", re.IGNORECASE)


def _strings(name):
    return json.loads((I18N / name).read_text())


def test_the_wave_screens_and_labels_never_say_phase():
    waves = _strings("en.waves.json")
    assert waves and all(k.startswith("waves.") for k in waves)
    shell = _strings("en.json")
    base = _strings("en.baselines.json")
    shown = {**waves, "nav.waves": shell["nav.waves"], "baselines.area.PHASE": base["baselines.area.PHASE"],
             **{k: v for k, v in base.items() if k.startswith(("baselines.entity.", "baselines.field."))
                and PHASE.search(k)}}
    assert {"baselines.entity.phase", "baselines.entity.solution_phase", "baselines.field.phase_code",
            "baselines.field.phase_id"} <= set(shown)
    assert [f"{k}: {v}" for k, v in shown.items() if PHASE.search(v)] == []


def test_every_freeze_check_line_about_waves_has_wave_wording(db):
    from services.consistency import consistency_check
    base = _strings("en.baselines.json")
    keys = [k for k in consistency_check(None, db) if PHASE.search(k)]
    assert len(keys) == 2
    labels = {k: base.get(f"baselines.line.{k}") for k in keys}
    assert all(labels.values()), labels
    assert [v for v in labels.values() if PHASE.search(v)] == []
    others = {k: base.get(f"baselines.line.{k}") for k in ("solution_dependency_cycle",
                                                            "solution_dependency_under_inactive")}
    assert all(others.values()), others


def test_the_component_label_and_every_refusal_say_wave():
    from seeds.seed_code_master import LIBRARY
    comps = dict(next(rows for cat, _, rows in LIBRARY if cat == "PROJECT_COMPONENT"))
    assert comps["PHASING"] == "Waves"
    tree = ast.parse((ROOT / "backend" / "services" / "phasing.py").read_text())
    details = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "HTTPException" and len(node.args) > 1:
            msg = node.args[1]
            parts = [v.value for v in ast.walk(msg) if isinstance(v, ast.Constant) and isinstance(v.value, str)]
            details.append(" ".join(parts))
    assert len(details) >= 15
    assert [d for d in details if PHASE.search(d)] == []

"""SAMPLE DATA, made up. Loads "Sample Motors Thailand - LEVEL 5 SAMPLE 2" (SMT5V: 1 to 14 level-5 processes under each
of 84 level-4 ones, 39 of them ending in a condition) into a local Value Bridge, only through its API and the same
upload checks a person's file goes through:
    ./venv/bin/python scripts/load_level5_sample.py --api http://localhost:8111 --login ~/.vb-demo/login.txt
Localhost only. Each stage adds only what is missing, so an interrupted load is finished by running it again; once the
last interface is described the project counts as complete and a run changes nothing.
The first sample (SMT5, always 3 processes) is a project of its own: where it was loaded it stays as it is.

SMT3 (84 processes at level 3) and SMT84 (the same 84, each alone under its own level-4 function) exist to compare
speed; only scripts/measure_level5_sample.py loads them, into a test copy."""
import argparse
import io
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
import openpyxl

SAMPLE = Path(__file__).resolve().parent.parent / "seeds" / "level5_sample"
sys.path.insert(0, str(SAMPLE))
from check_sample import Level4, breakdown  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
COMPONENTS = ["FUNCTION_REQUIREMENT", "APPLICATION", "TO_BE_DFD"]
CLIENT = ("SMT", "Sample Motors Thailand")
PROJECTS = {"SMT3": "Sample Motors Thailand - 84 at level 3", "SMT84": "Sample Motors Thailand - 84 at level 5",
            "SMT5V": "Sample Motors Thailand - LEVEL 5 SAMPLE 2"}
FR_KINDS = (("FORM", "entry screen"), ("BATCH", "batch job"), ("REPORT", "report"))
# (name, source, target, what it carries, the source process it belongs to)
INTERFACES = (("Production request to MES", "ERP", "MES", "Production Request", "Confirm Order and Request Production"),
              ("Picking result to ERP", "MES", "ERP", "Picking Record", "Pick and Pack"),
              ("Dealer forecast to ERP", "EDI", "ERP", "Customer Forecast", "Receive Customer Forecast"))


class Api:
    def __init__(self, base: str, login: Path):
        if urlsplit(base).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise SystemExit("Refusing: this script only loads a Value Bridge on this machine (localhost).")
        self.http = httpx.Client(base_url=base, timeout=300, trust_env=False)
        said = dict(line.split("=", 1) for line in login.expanduser().read_text(encoding="utf-8").splitlines()
                    if "=" in line)
        r = self.http.post("/auth/login", json={"email": said["admin"].strip(), "password": said["password"].strip()})
        if r.status_code != 200:                    # never tried twice: five wrong passwords lock the address
            raise SystemExit(f"Sign-in refused ({r.status_code}). Check the sign-in file; nothing was changed.")
        if r.json()["must_change_password"]:
            raise SystemExit("This account must change its password first. Nothing was changed.")
        self.http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def call(self, method: str, path: str, **kw) -> httpx.Response:
        r = self.http.request(method, f"/api/v1/{path}", **kw)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text[:600]}")
        return r

    def get(self, path: str):
        return self.call("GET", path).json()

    def post(self, path: str, body: dict):
        return self.call("POST", path, json=body).json()

    def upload(self, path: str, content: bytes, media: str, name: str) -> None:
        """One file: validate, stop on any error, then commit with the counts the preview gave."""
        out = self.call("POST", path, content=content,
                        headers={"Content-Type": media, "X-VB-File-Name": quote(name)}).json()
        batch = out["batch"]
        if batch["error_count"]:
            bad = [f"{r.get('business_key')}: {e['message']}" for r in out["rows"] for e in r["errors"]][:10]
            raise SystemExit(f"{name}: {batch['error_count']} rows refused, nothing written.\n  " + "\n  ".join(bad))
        self.post(f"bulk/batches/{batch['import_batch_id']}/commit",
                  {"row_version": batch["row_version"], "acknowledged_inserts": batch["insert_count"],
                   "acknowledged_updates": batch["update_count"], "acknowledged_retires": batch["retire_count"]})


@dataclass
class Plan:
    """What one project must hold."""
    nodes: list[tuple[str, str]] = field(default_factory=list)                    # functions: (code, name)
    flows: dict[str, tuple[list, list]] = field(default_factory=dict)             # parent code -> (parties, steps)
    entities: list[dict] = field(default_factory=list)
    fields: list[dict] = field(default_factory=list)
    last_step: dict[str, tuple[str, str]] = field(default_factory=dict)           # source process -> (parent, step)
    decisions: dict[str, tuple[str, list]] = field(default_factory=dict)          # step -> (question, [(answer, step)])

    def steps(self) -> dict[tuple[str, str], dict]:
        return {(parent, s["name"]): s for parent, (_, steps) in self.flows.items() for s in steps}


def source() -> dict:
    return json.loads((SAMPLE / "source.json").read_text(encoding="utf-8"))


def split(step: dict, row: Level4, kinds: dict[str, str]) -> tuple[list[dict], dict[str, str]]:
    """One source process as the steps of `row`, and the working records they pass on (name -> description). The first
    step takes what starts the process and half its inputs, the second the other half; the publishing one gives the
    outputs. A plain process passes one record along, any other one record per step."""
    shared = f"{step['name']} Work Record"
    records: dict[str, str] = {}
    inputs, flows = step.get("inputs", []), step.get("external_flows", [])
    first = (len(inputs) + 1) // 2 if len(row.steps) > 1 else len(inputs)

    def record_of(name: str) -> str:
        return shared if row.is_plain else f"{name} Record"

    used = {s for name in row.steps for s in row.reads(name)}
    out = []
    for n, name in enumerate(row.steps, 1):
        ends = name == row.publishes
        writes = list(step.get("outputs", [])) if ends else []
        if not ends or name in used:                    # a step after the publishing one still needs something to use
            writes.append(record_of(name))
            records[record_of(name)] = f"SAMPLE. Working record of \"{step['name'] if row.is_plain else name}\"."
        code = row.done_by.get(name)
        out.append({
            "key": f"S{n}", "name": name, "outputs": writes,
            "description": f"SAMPLE. {name}, step {n} of {len(row.steps)} of \"{step['name']}\": {step['description']}",
            "performer": {"kind": kinds[code], "code": code} if code else step["performer"],
            "triggers": (step.get("triggers", []) if n == 1 else []) + ([row.triggers[name]] if name in row.triggers else []),
            "inputs": list(dict.fromkeys([*(record_of(s) for s in row.reads(name)),
                                          *(inputs[:first] if n == 1 else inputs[first:] if n == 2 else [])])),
            "external_flows": [f for f in flows if (f["direction"] == "I" and n == 1) or (f["direction"] == "O" and ends)]})
    return out, records


def make_plan(code: str, src: dict) -> Plan:
    plan = Plan(nodes=[(f["code"], f["name"]) for f in src["functions"]], entities=list(src["entities"]),
                fields=list(src["fields"]))
    if code == "SMT3":
        for flow in src["flows"]:
            plan.flows[flow["parent"]] = (flow["external_entities"], flow["steps"])
            plan.last_step.update({s["name"]: (flow["parent"], s["name"]) for s in flow["steps"]})
        return plan
    pairs = [(flow, step) for flow in src["flows"] for step in flow["steps"]]
    groups: dict[tuple[str, str], str] = {}
    in_area: dict[str, int] = {}
    in_group: dict[str, int] = {}
    kinds = {x["code"]: kind for part, kind in (("units", "ORG_UNIT"), ("roles", "ORG_ROLE"), ("systems", "APPLICATION"))
             for x in src[part]}
    for row, (flow, step) in zip(breakdown(), pairs, strict=True):
        area, group = row.area, row.group
        if (area, group) not in groups:
            in_area[area] = in_area.get(area, 0) + 1
            groups[(area, group)] = f"{area}.{in_area[area]:02d}"
            plan.nodes.append((groups[(area, group)], group))
        parent = groups[(area, group)]
        in_group[parent] = in_group.get(parent, 0) + 1
        node = f"{parent}.{in_group[parent]:02d}"
        plan.nodes.append((node, step["name"]))
        steps, records = ([step], {}) if code == "SMT84" else split(step, row, kinds)
        used = {f["external"] for f in step.get("external_flows", [])}
        plan.flows[node] = ([e for e in flow["external_entities"] if e["key"] in used], steps)
        plan.last_step[step["name"]] = (node, step["name"] if code == "SMT84" else row.publishes)
        if code == "SMT5V":
            plan.decisions.update(row.decisions)
        for record, description in records.items():
            plan.entities.append({"de_name": record, "description": description})
            plan.fields += [
                {"de_name": record, "field_name": "Record Number", "data_type": "STRING", "length": 20,
                 "mandatory": "Y", "pk_position": 1},
                {"de_name": record, "field_name": "Work Date", "data_type": "DATE", "mandatory": "Y"},
                {"de_name": record, "field_name": "Progress Note", "data_type": "STRING", "length": 200,
                 "mandatory": "N"}]
    return plan


def system_of(step: dict, units_of_role: dict[str, str]) -> str:
    who = step["performer"]
    if who["kind"] == "APPLICATION":
        return who["code"]
    unit = units_of_role.get(who.get("code"), who.get("code"))
    if unit == "PUR" and step.get("external_flows"):
        return "EDI"
    return "MES" if unit in ("MFG", "QC", "WH") else "ERP"


# ---- workbooks -----------------------------------------------------------------------------------------------------
def sheet_of(book, tag: str):
    ws = next(w for w in book.worksheets if w["A1"].value == f"sheet:{tag}")
    return ws, {c.value: c.column for c in ws[1][1:] if c.value}


def saved(book) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def upload_rows(api: Api, pid: int, slug: str, tag: str, rows: list[dict]) -> None:
    if not rows:
        return
    book = openpyxl.load_workbook(io.BytesIO(api.call("GET", f"projects/{pid}/bulk/templates/{slug}").content))
    ws, cols = sheet_of(book, tag)
    for n, row in enumerate(rows, 3):
        for key, value in row.items():
            ws.cell(row=n, column=cols[key], value=value)
    api.upload(f"projects/{pid}/bulk/{slug}/validate", saved(book), XLSX, f"sample-{slug}.xlsx")


def fill_statements(api: Api, pid: int, plan: Plan) -> None:
    """Only blank requirement texts are written; two of three of those are confirmed, the rest stay draft."""
    if all(b["br_statement"] for b in api.get(f"projects/{pid}/business-requirements")):
        return
    steps = plan.steps()
    book = openpyxl.load_workbook(io.BytesIO(
        api.call("GET", f"projects/{pid}/bulk/business-requirements/export").content))
    ws, cols = sheet_of(book, "BUSINESS_REQUIREMENT")
    for n in range(3, ws.max_row + 1):
        code, name = (ws.cell(row=n, column=cols[c]).value for c in ("hier_code", "step_name"))
        step = steps.get((str(code).rpartition(".")[0], name))
        if step is None or ws.cell(row=n, column=cols["br_statement"]).value:
            continue
        reads = ", ".join(step.get("inputs", [])) or "what the outside party or the trigger gives"
        writes = ", ".join(step.get("outputs", [])) or "what is sent to the outside party"
        ws.cell(row=n, column=cols["br_statement"],
                value=f"SAMPLE. The user can do \"{name}\" in one place. It uses {reads} and records {writes}.")
        if n % 3:
            ws.cell(row=n, column=cols["status_code"], value="CONFIRMED")
    api.upload(f"projects/{pid}/bulk/business-requirements/validate", saved(book), XLSX, "sample-requirements.xlsx")


# ---- the load ------------------------------------------------------------------------------------------------------
def project_id(api: Api, code: str) -> int:
    found = next((p for p in api.get("projects") if p["project_code"] == code), None)
    if found is None:
        client = next((c for c in api.get("clients") if c["client_code"] == CLIENT[0]), None) or \
            api.post("clients", {"client_code": CLIENT[0], "client_name": CLIENT[1], "industry": "Automotive"})
        found = api.post("projects", {"client_id": client["client_id"], "project_code": code,
                                      "project_name": PROJECTS[code], "component_codes": COMPONENTS,
                                      "is_restricted": False})
    elif found["project_name"] != PROJECTS[code]:
        raise SystemExit(f"Project {code} exists under another name ({found['project_name']}). Nothing was changed.")
    return found["project_id"]


def is_complete(api: Api, pid: int) -> bool:
    done = {r["interface_name"] for r in api.get(f"projects/{pid}/interfaces")["rows"] if r["is_complete"]}
    return {i[0] for i in INTERFACES} <= done


def masters(api: Api, pid: int, src: dict) -> dict[str, int]:
    units = {u["org_unit_code"]: u["org_unit_id"] for u in api.get(f"projects/{pid}/org-units")}
    for u in src["units"]:
        if u["code"] not in units:
            units[u["code"]] = api.post(f"projects/{pid}/org-units", {
                "org_unit_code": u["code"], "org_unit_name": u["name"], "level_code": "DEPARTMENT"})["org_unit_id"]
    roles = {r["org_role_code"] for r in api.get(f"projects/{pid}/org-roles")}
    for r in src["roles"]:
        if r["code"] not in roles:
            api.post(f"projects/{pid}/org-roles", {"org_unit_id": units[r["unit"]], "org_role_code": r["code"],
                                                   "org_role_name": r["name"]})
    apps = {a["application_code"]: a["application_id"] for a in api.get(f"projects/{pid}/applications")}
    for a in src["systems"]:
        if a["code"] not in apps:
            apps[a["code"]] = api.post(f"projects/{pid}/applications", {
                "application_code": a["code"], "application_name": a["name"],
                "lifecycle_code": "TO_BE"})["application_id"]
    return apps


def data_model(api: Api, pid: int, plan: Plan) -> None:
    live = {e["de_name"] for e in api.get(f"projects/{pid}/data-entities")}
    upload_rows(api, pid, "data-entities", "DATA_ENTITY", [e for e in plan.entities if e["de_name"] not in live])
    empty = {e["de_name"] for e in api.get(f"projects/{pid}/data-entities") if not e["live_field_count"]}
    upload_rows(api, pid, "data-fields", "DATA_FIELD", [f for f in plan.fields if f["de_name"] in empty])


def chart(api: Api, pid: int, plan: Plan) -> None:
    live = {n["hier_code"] for n in api.get(f"projects/{pid}/bfc-tree")}
    upload_rows(api, pid, "business-functions", "BFC_NODE",
                [{"hier_code": c, "node_name": n, "is_process": "N"} for c, n in sorted(plan.nodes) if c not in live])


def flows(api: Api, pid: int, plan: Plan) -> None:
    tree = api.get(f"projects/{pid}/bfc-tree")
    ids = {n["hier_code"]: n["bfc_node_id"] for n in tree}
    have = {n["hier_code"].rpartition(".")[0] for n in tree if n["is_process"]}
    for parent, (parties, steps) in plan.flows.items():
        if parent in have:                          # one file is one transaction: all of its steps, or none
            continue
        doc = {"format": "vb-process-flow/2.0", "parent": {"hier_code": parent}, "mode": "merge",
               "external_entities": parties, "steps": steps}
        api.upload(f"projects/{pid}/bulk/process-flow/validate?anchor_bfc_node_id={ids[parent]}&mode=merge",
                   json.dumps(doc).encode(), "application/json", f"sample-flow-{parent}.json")


def conditions(api: Api, pid: int, plan: Plan) -> None:
    """After every flow is in, since a case may lead into another diagram. A condition a person changed is left alone."""
    ids = {n["node_name"]: n["bfc_node_id"] for n in api.get(f"projects/{pid}/bfc-tree") if n["is_process"]}
    for step, (question, cases) in plan.decisions.items():
        path = f"bfc-nodes/{ids[step]}/decision"
        now = api.get(path)
        if now["question"] is None:
            api.call("PUT", path, json={"row_version": now["row_version"], "question": question, "cases": [
                {"case_label": answer, "next_bfc_node_id": ids[to] if to else None} for answer, to in cases]})


def brs_by_step(api: Api, pid: int) -> dict[tuple[str, str], dict]:
    """(parent code, step name) -> the step's requirement, in chart order."""
    brs = {b["bfc_node_id"]: b for b in api.get(f"projects/{pid}/business-requirements")}
    tree = sorted(api.get(f"projects/{pid}/bfc-tree"), key=lambda n: n["hier_code"])
    return {(n["hier_code"].rpartition(".")[0], n["node_name"]): brs[n["bfc_node_id"]] for n in tree
            if n["is_process"]}


def requirement_systems(api: Api, pid: int, plan: Plan, apps: dict[str, int], roles: dict[str, str]) -> None:
    named = {b["br_id"] for a in apps.values() for b in api.get(f"applications/{a}/business-requirements")}
    brs = brs_by_step(api, pid)
    for n, (key, step) in enumerate(plan.steps().items()):
        if brs[key]["br_id"] not in named:
            fit = ("FIT", "FIT", "GAP", "NOT_JUDGED")[n % 4]
            api.post(f"business-requirements/{brs[key]['br_id']}/applications", {
                "application_id": apps[system_of(step, roles)], "fit_code": fit,
                "fit_reason": "SAMPLE. The standard function does not cover this step." if fit == "GAP" else None})


def functions(api: Api, pid: int, plan: Plan, roles: dict[str, str]) -> None:
    live = {f["fr_name"] for f in api.get(f"projects/{pid}/function-requirements")}
    brs = brs_by_step(api, pid)
    rows = []
    for n, (key, step) in enumerate(plan.steps().items()):
        kind, noun = FR_KINDS[n % 3]
        rows.append({"fr_name": f"{key[1]} - {noun}", "fr_type_code": kind, "system_code": system_of(step, roles),
                     "br_numbers": brs[key]["br_number"], "description": f"SAMPLE. The {noun} for \"{key[1]}\"."})
    for name, _src, _dst, carried, process in INTERFACES:
        rows.append({"fr_name": name, "fr_type_code": "INTERFACE", "description": f"SAMPLE. Carries {carried}.",
                     "br_numbers": brs[plan.last_step[process]]["br_number"]})
    upload_rows(api, pid, "function-requirements", "FUNCTION_REQUIREMENT", [r for r in rows if r["fr_name"] not in live])


def interfaces(api: Api, pid: int, apps: dict[str, int]) -> None:
    frs = {f["fr_name"]: f["fr_id"] for f in api.get(f"projects/{pid}/function-requirements")}
    done = {r["interface_name"] for r in api.get(f"projects/{pid}/interfaces")["rows"] if r["is_described"]}
    entities = {e["de_name"]: e["data_entity_id"] for e in api.get(f"projects/{pid}/data-entities")}
    for name, src, dst, carried, _process in INTERFACES:
        if name not in done:
            api.call("PUT", f"function-requirements/{frs[name]}/interface", json={
                "source_application_id": apps[src], "target_application_id": apps[dst], "pattern_code": "PUSH",
                "method_code": "API", "frequency_code": "DAILY", "carried": [{"data_entity_id": entities[carried]}]})


def load(api: Api, code: str) -> tuple[int, dict[str, float]]:
    """The project's id, and seconds per stage (empty when it was already complete)."""
    src = source()
    plan, roles = make_plan(code, src), {r["code"]: r["unit"] for r in src["roles"]}
    pid = project_id(api, code)
    if is_complete(api, pid):
        print(f"{code}: already complete, nothing changed.")
        return pid, {}
    took: dict[str, float] = {}

    def stage(name: str, work, *args):
        start = time.perf_counter()
        out = work(api, pid, *args)
        took[name] = round(time.perf_counter() - start, 2)
        print(f"{code}: {name} {took[name]} s", flush=True)
        return out

    apps = stage("organisation and systems", masters, src)
    stage("data model", data_model, plan)
    stage("function chart", chart, plan)
    stage("process flows", flows, plan)
    stage("conditions", conditions, plan)
    stage("requirement texts", fill_statements, plan)
    stage("requirement systems", requirement_systems, plan, apps, roles)
    stage("function requirements", functions, plan, roles)
    stage("interfaces", interfaces, apps)
    return pid, took


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Load the level-5 sample project (SMT5V) into a local Value Bridge.")
    ap.add_argument("--api", required=True, help="for example http://localhost:8111")
    ap.add_argument("--login", required=True, type=Path, help="the demo's sign-in file; its password is never shown")
    args = ap.parse_args()
    api = Api(args.api, args.login)
    pid, _ = load(api, "SMT5V")
    tree = api.get(f"projects/{pid}/bfc-tree")
    print("per level:", {lv: sum(n["level_no"] == lv for n in tree) for lv in range(1, 6)},
          "processes:", sum(n["is_process"] for n in tree))

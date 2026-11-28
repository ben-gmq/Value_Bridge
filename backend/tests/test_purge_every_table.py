"""Slice 16 — the purge over every table (VB-011; sara M3 on step 10; schema §8 "plants two projects touching every
table").

Grade 1. Two full projects (the showcase, twice) plus a row in each table the showcase leaves empty, for BOTH projects;
a self-check fails naming any DELETE table either project leaves empty, so the next slice's table cannot slip
through untested. Then one project is purged: nothing of it remains in any table, and every row of the other is
byte-identical — read with predicates written here, not the purge's own (sara: a circular check proves nothing)."""
import pytest
from sqlalchemy import select, text

from database import SessionLocal
from models import AppUser
from seeds.demo_showcase import build_showcase
from services import purge_run
from tests.conftest import OWNER_URL
from tests.test_archive import INSTANCE, arch  # noqa: F401 — arch is a fixture
from tests.test_baseline import owner_exec
from tests.test_purge_requests import admins, approve, codes, req  # noqa: F401 — admins is a fixture
from tests.test_purge_run import EXECUTOR, age, owner, q
from tests.test_scope_api import API

PW = "Passw0rd!Passw0rd"


def _post(client, h, path, body, expect=201):
    r = client.post(f"{API}{path}", headers=h, json=body)
    assert r.status_code == expect, (path, r.text)
    return r.json()


def _plant_rest(client, h, pid):
    """A row in every table the showcase leaves empty, through the API where a rule guards it, else as the owner."""
    brs = client.get(f"{API}/projects/{pid}/business-requirements", headers=h).json()
    apps = client.get(f"{API}/projects/{pid}/applications", headers=h).json()
    des = client.get(f"{API}/projects/{pid}/data-entities", headers=h).json()
    sols = client.get(f"{API}/projects/{pid}/solutions", headers=h).json()
    units = client.get(f"{API}/projects/{pid}/org-units", headers=h).json()
    br = brs[0]
    stk = _post(client, h, f"/projects/{pid}/stakeholders", {"stakeholder_name": "Plant", "org_unit_id": units[0]["org_unit_id"]})
    iss = _post(client, h, f"/projects/{pid}/issues", {"title": "Plant", "severity_code": "HIGH", "issue_type_code": "DATA",
                                                        "raised_by_stakeholder_id": stk["stakeholder_id"]})
    _post(client, h, f"/issues/{iss['issue_id']}/brs", {"br_id": br["br_id"]})
    wv = _post(client, h, f"/projects/{pid}/phases", {"phase_code": "PLW", "phase_name": "Plant wave", "status_code": "PLANNED"})
    r = client.put(f"{API}/solutions/{sols[0]['solution_id']}/phase-split", headers=h,
                   json={"based_on": [], "rows": [{"phase_id": wv["phase_id"], "portion_pct": "100"}]})
    assert r.status_code == 200, r.text
    _post(client, h, f"/solutions/{sols[1]['solution_id']}/dependencies", {"depends_on_solution_id": sols[0]["solution_id"]})
    fl = _post(client, h, f"/business-requirements/{br['br_id']}/flows",
               {"data_entity_id": des[0]["data_entity_id"], "source_application_id": apps[0]["application_id"],
                "target_application_id": apps[1]["application_id"], "flow_note": None})
    _post(client, h, f"/business-requirements/{br['br_id']}/flows/interface-fr",
          {"flow_ids": [fl["br_system_flow_id"]], "fr_type_code": "INTERFACE", "fr_name": "Plant feed"})
    # an as-is step, for the step-level RACI the as-is chart keeps (D-64)
    l1 = _post(client, h, f"/projects/{pid}/bfc-nodes", {"node_name": "As-is area", "parent_bfc_node_id": None,
                                                        "bfc_set": "AS_IS"})
    l2 = _post(client, h, f"/projects/{pid}/bfc-nodes", {"node_name": "As-is group", "bfc_set": "AS_IS",
                                                        "parent_bfc_node_id": l1["bfc_node_id"]})
    asis = _post(client, h, f"/projects/{pid}/bfc-nodes", {"node_name": "As-is step", "bfc_set": "AS_IS",
                                                          "parent_bfc_node_id": l2["bfc_node_id"], "is_process": True})
    own = f"""
        INSERT INTO application_bfc_node (project_id, application_id, bfc_node_id, created_by)
          SELECT {pid}, {apps[0]['application_id']}, bfc_node_id, created_by FROM bfc_node
          WHERE project_id = {pid} AND is_process LIMIT 1;
        INSERT INTO br_data_field (project_id, br_id, data_entity_id, crud_code, data_field_id, created_by)
          SELECT b.project_id, b.br_id, b.data_entity_id, b.crud_code, f.data_field_id, b.created_by
          FROM br_data_entity b JOIN data_field f ON f.data_entity_id = b.data_entity_id
          WHERE b.project_id = {pid} AND b.is_active AND b.crud_code IN ('C', 'R', 'U') ORDER BY b.br_data_entity_id LIMIT 1;
        INSERT INTO bfc_node_flow (project_id, flow_type, from_bfc_node_id, created_by)
          SELECT {pid}, 'SEQUENCE', bfc_node_id, created_by FROM bfc_node WHERE project_id = {pid} AND is_process LIMIT 1;
        INSERT INTO bfc_node_org_role (project_id, bfc_node_id, org_role_id, raci_code_id, raci_behaviour, created_by)
          SELECT n.project_id, n.bfc_node_id, r.org_role_id, c.code_id, c.behaviour_code, n.created_by
          FROM bfc_node n, org_role r, code_master c WHERE n.bfc_node_id = {asis['bfc_node_id']} AND r.project_id = {pid}
          AND c.category = 'RACI_TYPE' AND c.project_id IS NULL ORDER BY c.sort_order LIMIT 1;
        INSERT INTO project_member (project_id, app_user_id, access_level, created_by)
          SELECT {pid}, app_user_id, 'VIEW', app_user_id FROM app_user WHERE email = 'reviewer@example.test';
        INSERT INTO user_access_grant (app_user_id, project_id, project_role_code_id, granted_by_user_id, created_by)
          SELECT u.app_user_id, {pid}, c.code_id, u.app_user_id, u.app_user_id FROM app_user u, code_master c
          WHERE u.email = 'reviewer@example.test' AND c.project_id IS NULL ORDER BY c.code_id LIMIT 1;   -- retired table: any code
        INSERT INTO diagram_layout (project_id, diagram_type, data_entity_id, x, y, created_by)
          SELECT {pid}, 'ERD', data_entity_id, 1, 2, created_by FROM data_entity WHERE project_id = {pid} LIMIT 1;
        INSERT INTO import_batch (project_id, target_entity, file_name, source_format, uploaded_by_user_id, status_code_id)
          SELECT {pid}, 'DATA_ENTITY', 'plant.xlsx', 'XLSX', u.app_user_id, c.code_id FROM app_user u, code_master c
          WHERE u.email = 'admin@example.test' AND c.category = 'IMPORT_STATUS' AND c.code = 'VALIDATED' AND c.project_id IS NULL;
        INSERT INTO import_row (import_batch_id, target_entity, row_kind, verdict, is_valid, sheet_row_no, payload,
                                error_detail, warning_detail)
          SELECT import_batch_id, 'DATA_ENTITY', 'DATA_ENTITY', 'INSERT', true, 2, '{{}}', '[]', '[]'
          FROM import_batch WHERE project_id = {pid};
        INSERT INTO project_code_visibility (project_id, code_id, created_by)
          SELECT {pid}, c.code_id, u.app_user_id FROM code_master c, app_user u
          WHERE c.category = 'ISSUE_TYPE' AND c.code = 'OTHER' AND c.project_id IS NULL AND u.email = 'admin@example.test';
        INSERT INTO code_master (category, code, label, sort_order, is_system, project_id, created_by)
          SELECT 'ISSUE_TYPE', 'PLANT', 'Plant', 99, false, {pid}, app_user_id FROM app_user WHERE email = 'admin@example.test'
    """
    owner_exec(own)


@pytest.fixture
def full(client, world, admins, arch):
    h = world["admin"]
    with SessionLocal() as db:
        admin = db.scalars(select(AppUser).where(AppUser.email == "admin@example.test")).one()
        a = build_showcase(db, admin, "example.test", PW, tag="A")
        b = build_showcase(db, admin, "example.test", PW, tag="B")
    for pid in (a, b):
        _plant_rest(client, h, pid)
        # the showcase leaves an unfinished step after its last freeze ("changed since"); retire it so a new
        # baseline holds the planted rows (a retired step's rows stay, so every table still has rows to purge)
        blocked = client.get(f"{API}/projects/{pid}/baselines/next", headers=h, params={"bump": "MINOR"}).json()
        for nid in {n["bfc_node_id"] for rows in (blocked.get("freeze_blocking") or {}).values() for n in rows}:
            prev = client.get(f"{API}/bfc-nodes/{nid}/retire-preview", headers=h).json()
            r = client.post(f"{API}/bfc-nodes/{nid}/retire-with-dependents", headers=h,
                            json={"confirm_hash": prev["confirm_hash"]})
            assert r.status_code == 204, r.text
        pv = client.get(f"{API}/projects/{pid}/baselines/next", headers=h, params={"bump": "MINOR"}).json()
        r = client.post(f"{API}/projects/{pid}/baselines/freeze", headers=h,
                        json={"note": None, "bump": "MINOR", "confirm_text": pv["confirm_text"],
                              "preview_digest": pv["preview_digest"]})
        assert r.status_code == 201, r.text
    return {"a": a, "b": b}


def _independent_counts(pid):
    """Rows of `pid` per DELETE table, by predicates written here (project_id, the header for shadows, the batch for
    import rows) — not the purge's."""
    out = {}
    with owner() as c:
        delete, _ = purge_run.classify(c)
        for t in sorted(delete):
            if t in purge_run.SHADOW_TABLES:
                where = "baseline_id IN (SELECT baseline_id FROM baseline WHERE project_id = :p)"
            elif t == "import_row":
                where = "import_batch_id IN (SELECT import_batch_id FROM import_batch WHERE project_id = :p)"
            else:
                where = "project_id = :p"
            out[t] = c.execute(text(f"SELECT count(*) FROM {t} WHERE {where}"), {"p": pid}).scalar()
    return out


def _others(pid):
    """md5 of every row not of `pid`, per table in public (purge records excepted)."""
    with owner() as c:
        tables = [r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                                               "AND tablename NOT IN ('project_purge', 'project_purge_key', 'alembic_version')"))]
        out = {}
        for t in sorted(tables):
            cols = {r[0] for r in c.execute(text("SELECT column_name FROM information_schema.columns "
                                                 "WHERE table_schema = 'public' AND table_name = :t"), {"t": t})}
            where = "true"
            if "project_id" in cols and t not in purge_run.SHADOW_TABLES:
                where = "project_id IS DISTINCT FROM :p"
            elif t in purge_run.SHADOW_TABLES:
                where = "baseline_id NOT IN (SELECT baseline_id FROM baseline WHERE project_id = :p)"
            elif t == "import_row":
                where = "import_batch_id NOT IN (SELECT import_batch_id FROM import_batch WHERE project_id = :p)"
            if t == "audit_event":
                where += " AND event_type NOT IN ('PROJECT_PURGED', 'PURGE_KEYS_DESTROYED')"
            out[t] = c.execute(text(f"SELECT count(*), md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) "
                                    f"FROM public.{t} x WHERE {where}"), {"p": pid}).one()
    return out


def test_every_delete_table_holds_rows_of_both_projects_then_one_purge_takes_only_its_own(full, client, world, admins,
                                                                                        arch):
    a, b = full["a"], full["b"]
    ca, cb = _independent_counts(a), _independent_counts(b)
    empty = sorted(t for t in ca if not ca[t] or not cb[t])
    assert empty == [], f"plant a row of both projects in: {empty}"
    before = _others(a)
    c = codes(client, world, a)
    pp = approve(client, admins["b"], req(client, admins["a"], a, c), c)
    age(pp)
    store, keys = arch
    with owner() as conn:
        done = purge_run.run(conn, pp["project_purge_id"], c, EXECUTOR, store, keys, INSTANCE)
    assert done["counts"] == {t: n for t, n in ca.items() if n}
    assert all(n == 0 for n in _independent_counts(a).values())
    assert _others(a) == before
    assert _independent_counts(b) == cb
    assert q("SELECT count(*) FROM project WHERE project_id = :p", p=b)[0][0] == 1
    _ = OWNER_URL

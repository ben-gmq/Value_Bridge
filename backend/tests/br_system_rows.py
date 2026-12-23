"""Naming, judging and removing a requirement's systems through the API (UF-3) — shared by the tests that need them.
Imports only test_scope_api, so any test module can use it without a circular import."""
from tests.test_scope_api import API


def name(client, ed, br, a, fit="NOT_JUDGED", reason=None, headers=None, expect=201):
    r = client.post(f"{API}/business-requirements/{br['br_id']}/applications", headers=headers or ed["h"],
                    json={"application_id": a["application_id"], "fit_code": fit, "fit_reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


def judge(client, ed, row, expect=200, **body):
    r = client.patch(f"{API}/business-requirements/{row['br_id']}/applications/{row['br_application_id']}",
                     headers=ed["h"], json={"row_version": row["row_version"], **body})
    assert r.status_code == expect, r.text
    return r.json()


def drop(client, ed, row, expect=200):
    r = client.delete(f"{API}/business-requirements/{row['br_id']}/applications/{row['br_application_id']}",
                      headers=ed["h"], params={"row_version": row["row_version"]})
    assert r.status_code == expect, r.text
    return r.json()


def listed(client, ed, br):
    r = client.get(f"{API}/business-requirements/{br['br_id']}/applications", headers=ed["rv"])
    assert r.status_code == 200, r.text
    return {s["application_code"]: s for s in r.json()}


def none_needed(client, ed, br, value=True, expect=200):
    cur = client.get(f"{API}/business-requirements/{br['br_id']}", headers=ed["h"]).json()
    r = client.patch(f"{API}/business-requirements/{br['br_id']}", headers=ed["h"],
                     json={"row_version": cur["row_version"], "no_system_needed": value})
    assert r.status_code == expect, r.text
    return r.json()


def link_fr(client, ed, br, f):
    r = client.post(f"{API}/business-requirements/{br['br_id']}/function-requirements", headers=ed["h"],
                    json={"fr_id": f["fr_id"]})
    assert r.status_code == 201, r.text
    return r.json()

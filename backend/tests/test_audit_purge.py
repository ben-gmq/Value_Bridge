"""Slice 16 step 9 — the audit log under a purge (migration 0075; slice16_schema §5, §12.8; spec §18 S8; Q-69 (b)).

Grade 1: a purge that takes another project's history, or its own purge record, destroys the evidence of what was
removed and by whom. Proven as the owner inside the purge (strongest position): the project's own events delete, the
seven kept purge types never do, another project's events never do, and nothing is ever updated."""
import pytest
from sqlalchemy import create_engine, text

from services.purge import KEPT_EVENTS as KEPT
from tests.conftest import OWNER_URL
from tests.test_baseline import owner_exec
from tests.test_purge_bypass import _waive, try_as, two  # noqa: F401 — two is a fixture
from tests.test_purge_requests import admins  # noqa: F401 — admins is a fixture
from tests.test_scope_api import ed  # noqa: F401 — ed is a fixture


def _events(project_id, *types):
    owner_exec("; ".join(f"INSERT INTO audit_event (event_type, project_id) VALUES ('{t}', {project_id})"
                         for t in types))


def test_inside_the_purge_the_project_history_goes_and_the_purge_record_stays(world, two):
    _waive(two["pp"])
    _events(two["p"], "ITEM_UPDATED")
    n = try_as(OWNER_URL, two["p"], "DELETE FROM audit_event WHERE project_id = :p", p=two["p"])
    assert n and n >= 1
    _events(world["p_sales"], "ITEM_UPDATED")
    with pytest.raises(Exception, match="DELETE on audit_event is not allowed"):
        try_as(OWNER_URL, two["p"], "DELETE FROM audit_event WHERE project_id = :p", p=world["p_sales"])
    with pytest.raises(Exception, match="DELETE on audit_event is not allowed"):    # outside any purge
        try_as(OWNER_URL, None, "DELETE FROM audit_event WHERE project_id = :p", p=two["p"])


@pytest.mark.parametrize("kept", KEPT)
def test_a_kept_purge_event_never_names_the_project_and_never_deletes(two, kept):
    """D2: written with the project id it is refused at once; written right (NULL) the purge cannot delete it."""
    with pytest.raises(Exception, match="ck_audit_kept_no_project"):
        _events(two["p"], kept)
    _waive(two["pp"])
    owner_exec(f"INSERT INTO audit_event (event_type, detail) VALUES ('{kept}', '{{\"purged_project_id\": {two['p']}}}')")
    with pytest.raises(Exception, match="not allowed|outside the purge"):
        try_as(OWNER_URL, two["p"], "DELETE FROM audit_event WHERE event_type = :t", t=kept)


def test_the_kept_list_names_the_events_the_service_writes_and_the_trigger_names_them_all():
    import re
    from pathlib import Path
    written = set(re.findall(r'_event\(db, "([A-Z_]+)"', (Path(__file__).parent.parent / "services/purge.py").read_text()))
    assert written and written <= set(KEPT)
    eng = create_engine(OWNER_URL)
    try:
        with eng.connect() as c:
            body = c.execute(text("SELECT pg_get_functiondef('fn_reject_modification_audit_purgeable'::regproc)")).scalar()
    finally:
        eng.dispose()
    assert sorted(re.findall(r"'([A-Z_]+)'", body.split("NOT IN", 1)[1].split(")", 1)[0])) == sorted(KEPT)

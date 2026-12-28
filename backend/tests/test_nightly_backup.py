"""The nightly backup (scripts/server_db.py nightly; docs/DEPLOY.md §5): a real pg_dump of the test database, and stand-ins
for the two PostgreSQL tools where a night has to fail."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from tests.conftest import OWNER_URL

REPO = Path(__file__).resolve().parents[2]
NAME = make_url(OWNER_URL).database
OLD = [f"{NAME}_202601{day:02}_173000.dump" for day in range(1, 16)]       # 15 nights


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "nightly"
    made.mkdir()
    for name in OLD:
        (made / name).write_text("an earlier night")
    return made


def server_db(tmp_path: Path, job: str, target: Path, tools: Path | None = None) -> subprocess.CompletedProcess:
    settings = tmp_path / "owner.env"
    settings.write_text(f"MIGRATION_DATABASE_URL='{OWNER_URL}'\n")
    path = f"{tools}:{os.environ['PATH']}" if tools else os.environ["PATH"]
    return subprocess.run([sys.executable, "-I", REPO / "scripts/server_db.py", job, settings, "MIGRATION_DATABASE_URL",
                           target], capture_output=True, text=True, env={**os.environ, "PATH": path})


def stand_in(tmp_path: Path, tool: str, body: str) -> Path:
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    (tools / tool).write_text(f"#!/bin/sh\n{body}\n")
    (tools / tool).chmod(0o755)
    return tools


def test_a_good_night_adds_a_complete_backup_and_keeps_the_newest_14(tmp_path, folder):
    (folder / f"{NAME}_20260101_000000.dump.part").write_text("cut off by a restart")
    (folder / "vb_other_db_20250101_000000.dump").write_text("not ours")
    (folder / f"{NAME}_by_hand.dump").write_text("not ours either")
    out = server_db(tmp_path, "nightly", folder)
    assert out.returncode == 0, out.stderr
    left = sorted(f.name for f in folder.iterdir())
    ours = [n for n in left if re.fullmatch(re.escape(NAME) + r"_\d{8}_\d{6}\.dump", n)]
    new = [n for n in ours if n not in OLD]
    assert len(ours) == 14 and len(new) == 1
    assert ours[:-1] == OLD[2:]                                     # the two oldest nights went, nothing else
    assert set(left) - set(ours) == {"vb_other_db_20250101_000000.dump", f"{NAME}_by_hand.dump"}
    assert (folder / new[0]).stat().st_mode & 0o777 == 0o600
    listed = subprocess.run(["pg_restore", "--list", folder / new[0]], capture_output=True, text=True, check=True).stdout
    assert " TABLE DATA public audit_event " in listed


@pytest.mark.parametrize("tool, body", [
    ("pg_dump", "exit 1"),
    ("pg_dump", 'for a; do case "$a" in --file=*) echo half > "${a#--file=}";; esac; done; exit 1'),     # disk full
    ("pg_dump", 'for a; do case "$a" in --file=*) echo junk > "${a#--file=}";; esac; done'),
    ("pg_restore", 'echo "1; 0 1 TABLE DATA public project vb_owner"'),                                 # tables missing
])
def test_a_failed_night_says_so_and_deletes_nothing(tmp_path, folder, tool, body):
    out = server_db(tmp_path, "nightly", folder, stand_in(tmp_path, tool, body))
    assert out.returncode != 0 and "The earlier ones are kept" in out.stderr
    assert sorted(f.name for f in folder.iterdir()) == OLD


def test_a_restore_refuses_a_database_that_holds_anything(tmp_path):
    out = server_db(tmp_path, "restore", tmp_path / "any.dump", stand_in(tmp_path, "pg_restore", "echo RAN"))
    assert out.returncode != 0 and "not empty" in out.stderr and "RAN" not in out.stdout


def test_the_install_and_the_updates_know_the_job():
    lib = (REPO / "scripts/server_lib.sh").read_text()
    jobs = re.search(r"^JOBS=\((.*)\)$", lib, re.M).group(1).split()
    assert sorted(jobs) == sorted(p.stem for p in (REPO / "deploy").glob("*.timer"))
    service = (REPO / "deploy/vb-backup-db.service").read_text()
    assert "User=vbops" in service and "server_db.py nightly" in service
    # every step of the guide that pauses the jobs pauses all of them
    for line in (REPO / "docs/DEPLOY.md").read_text().splitlines():
        if "disable --now" in line:
            assert all(f"{job}.timer" in line for job in jobs), line

"""The deploy scripts (docs/DEPLOY.md): what can be checked without a server. No database."""
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
VERSIONS = REPO / "backend/alembic/versions"


def pending(folder: Path, current: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", REPO / "scripts/pending_migrations.py", folder, current],
                          capture_output=True, text=True)


def migration(folder: Path, rev: str, before: str | None, body: str = "pass") -> None:
    (folder / f"{rev}_x.py").write_text(
        f"revision = {rev!r}\ndown_revision = {before!r}\n\n\ndef upgrade():\n    {body}\n\n\n"
        "def downgrade():\n    op.drop_table('only_on_the_way_back')\n")


def test_the_real_migrations_are_one_line_and_all_pending_on_an_empty_database():
    out = pending(VERSIONS, "none")
    assert out.returncode == 0, out.stderr
    names = [line for line in out.stdout.splitlines() if not line.startswith(" ")]
    assert sorted(names) == sorted(p.stem for p in VERSIONS.glob("*.py"))
    head = pending(VERSIONS, "head").stdout.strip()
    assert names[-1].startswith(head)
    assert pending(VERSIONS, head).stdout == ""


def test_only_what_comes_after_is_listed_and_only_upgrade_counts_as_removing(tmp_path):
    migration(tmp_path, "0001", None)
    migration(tmp_path, "0002", "0001", "op.drop_column('project', 'old')")
    migration(tmp_path, "0003", "0002")
    assert pending(tmp_path, "0001").stdout.splitlines() == [
        "0002_x", "    removes: op.drop_column('project', 'old')", "0003_x"]


def test_a_database_newer_than_the_version_is_refused(tmp_path):
    migration(tmp_path, "0001", None)
    out = pending(tmp_path, "0002")
    assert out.returncode == 3 and "does not contain" in out.stderr


def test_two_migrations_after_the_same_one_are_refused(tmp_path):
    migration(tmp_path, "0001", None)
    migration(tmp_path, "0002", "0001")
    migration(tmp_path, "0003", "0001")
    assert pending(tmp_path, "0001").returncode != 0


@pytest.mark.parametrize("name", ["deploy.sh", "first_install.sh", "server_update.sh", "server_lib.sh"])
def test_the_scripts_parse(name):
    out = subprocess.run(["bash", "-n", REPO / "scripts" / name], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def test_the_settings_file_is_never_committed():
    assert "/scripts/deploy.env" in (REPO / ".gitignore").read_text().splitlines()
    example = (REPO / "scripts/deploy.env.example").read_text()
    assert "PASSWORD=" not in example.upper()

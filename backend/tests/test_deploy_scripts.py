"""The deploy scripts (docs/DEPLOY.md): what can be checked without a server. No database."""
import os
import shutil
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


@pytest.mark.parametrize("name", ["deploy.sh", "first_install.sh", "server_update.sh", "server_lib.sh", "server_load_demo.sh",
                                  "../backend/scripts/demo_for_server.sh"])
def test_the_scripts_parse(name):
    out = subprocess.run(["bash", "-n", REPO / "scripts" / name], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


@pytest.mark.parametrize("name", ["scripts/deploy.sh", "backend/scripts/demo_for_server.sh"])
def test_what_the_guide_starts_by_name_is_executable(name):
    assert os.access(REPO / name, os.X_OK)


@pytest.mark.parametrize("typed,accepted", [("SHARED", True), ("shared", True), ("yes", False), ("", False)])
def test_a_typed_word_counts_in_capitals_or_not(typed, accepted):
    out = subprocess.run(["bash", "-c", '. "$1"; confirm "Type SHARED:" SHARED', "-", REPO / "scripts/server_lib.sh"],
                         input=f"{typed}\n", capture_output=True, text=True)
    assert (out.returncode == 0) is accepted and not out.stderr


def test_the_settings_file_is_never_committed():
    assert "/scripts/deploy.env" in (REPO / ".gitignore").read_text().splitlines()
    example = (REPO / "scripts/deploy.env.example").read_text()
    assert "PASSWORD=" not in example.upper()


def check_with(tmp_path: Path, target: str) -> tuple[subprocess.CompletedProcess, str]:
    """deploy.sh --check in a folder of its own, with a stand-in for ssh that only notes what it was called with."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "scripts/deploy.sh", tmp_path / "scripts/deploy.sh")
    (tmp_path / "scripts/deploy.env").write_text(f"VB_SSH_TARGET='{target}'\nVB_API_PORT=8003\n")
    (tmp_path / ".gitignore").write_text("/scripts/deploy.env\n")
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    calls = tmp_path / "calls"
    (tmp_path / "bin").mkdir()
    ssh = tmp_path / "bin/ssh"
    ssh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{calls}"\n')
    ssh.chmod(0o755)
    out = subprocess.run(["bash", tmp_path / "scripts/deploy.sh", "--check"], capture_output=True, text=True,
                         env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"})
    return out, calls.read_text() if calls.exists() else ""


@pytest.mark.parametrize("target", ["ben@10.0.0.4", "ben.o@company.com@10.0.0.4", "ben@company.com@web01.company.com"])
def test_a_plain_and_an_entra_id_login_reach_ssh_unchanged(tmp_path, target):
    out, calls = check_with(tmp_path, target)
    assert out.returncode == 0, out.stdout + out.stderr
    assert target in calls.splitlines()


@pytest.mark.parametrize("target", ["", "10.0.0.4", "a@b@c@10.0.0.4", "-F@10.0.0.4", "ben@company.com@", "ben@-x",
                                    "ben@10.0.0.4;id"])
def test_anything_else_is_refused_before_ssh(tmp_path, target):
    out, calls = check_with(tmp_path, target)
    assert out.returncode == 1 and "VB_SSH_TARGET must be" in out.stdout
    assert calls == ""

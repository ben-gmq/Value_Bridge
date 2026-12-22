"""After a restore, before the server starts: move the id counters on and remove again every project whose removal the
restore undid (services/repurge; docs/DEPLOY.md, After a restore). Run from backend/, as the owner, by Fortience IS, on
the host that holds the archive folders:
    ./venv/bin/python -m scripts.repurge --check                         # say what there is to do, and which two admins
                                                                         # could do it; changes nothing
    ./venv/bin/python -m scripts.repurge --operator "<your name>" \\
        --requester-email <admin 1> --approver-email <admin 2>
Both platform admins are at the keyboard and each types their own password: the one in use at the restore point. The
database still enforces that they are two different, independent admins and that the approver has held admin rights for
30 days. Each project is shown and its <client code>/<project code> typed, as in scripts.purge_project; answer promptly,
the project is locked while the prompt waits. Exits 0 only when nothing is left to do."""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402

from config import get_settings  # noqa: E402
from owner_config import owner_url  # noqa: E402
from scripts.purge_project import _plain, _report, _show  # noqa: E402
from services import repurge  # noqa: E402
from services.archive_store import from_settings  # noqa: E402
from services.purge_run import Refused  # noqa: E402


class KeysOutstanding(Exception):
    """The project is removed (committed); only its keys are not settled."""


def _again(eng, tomb, requester: int, approver: int, a, store, keys) -> bool:
    """One project. True when no key is outstanding."""
    removed = []

    def on_removed(plan) -> None:
        removed.append(plan)
        print(f"\nRemoved again: {_plain(plan.expected)}; {sum(plan.counts.values())} rows. Its keys:")
    try:
        _, results = repurge.remove_again(eng, tomb, requester, approver, a.operator, _show, store, keys, on_removed)
    except Exception as exc:  # noqa: BLE001 — once the removal has committed, never reported as "refused"
        if removed:
            raise KeysOutstanding(f"The project is removed, but its keys are outstanding ({exc}). Run "
                                  f"scripts.purge_project {removed[0].purge_id} --keys-only, then this again.") from exc
        raise
    _report(results)
    return all(k.destroyed for k in results)


def _show_pairs(eng) -> None:
    ready, waiting = repurge.pairs(eng)
    if ready:
        print("Admins who can remove a project together (requester, approver):")
        for r, a in ready:
            print(f"  {_plain(r)}, {_plain(a)}")
        return
    print("WARNING: no two admins can remove a project today, so a removal undone by a restore could not be done again "
          "and the server would stay down (docs/DEPLOY.md, The admins).")
    for r, a, day in waiting:
        print(f"  {_plain(r)}, {_plain(a)}: from {day:%Y-%m-%d}")


def _run(eng, store, keys, a) -> bool:
    """True when nothing is left to do."""
    found = repurge.look(eng, store, keys)
    if found.warning:
        print(f"WARNING: {found.warning}.")
    if a.check:
        _show_pairs(eng)
    if found.clear:
        print("Nothing to do: no removed project is back, and the id counters are past every id in the archive store.")
        return True
    print(f"This database was restored to before a removal: {found}.")
    if a.check:
        return False
    if found.unreadable:
        raise Refused("A removal record in the archive store cannot be read: call IS before going on.")
    for m in repurge.advance_counters(eng, store, keys, a.operator):
        print(f"Counter moved: the next {m.table} is number {m.highest_used + 1} (was {m.next_id}).")
    if found.undone:
        if not (a.requester_email and a.approver_email):
            raise Refused("--requester-email and --approver-email are needed: two platform admins remove a project.")
        requester = repurge.check_admin(eng, a.requester_email, getpass.getpass, a.operator)
        same = a.requester_email.strip().lower() == a.approver_email.strip().lower()
        approver = requester if same else repurge.check_admin(eng, a.approver_email, getpass.getpass, a.operator)
        settled = [_again(eng, tomb, requester, approver, a, store, keys) for tomb in found.undone]
        if not all(settled):
            print("Some keys are outstanding: see above, then run scripts.purge_project <request number> --keys-only.")
            return False
    left = repurge.look(eng, store, keys)
    print("Done: the server may start." if left.clear else f"Still to do: {left}.")
    return left.clear


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--operator")
    p.add_argument("--requester-email")
    p.add_argument("--approver-email")
    a = p.parse_args()
    a.operator = (a.operator or "").strip()
    if not a.check and not a.operator:
        raise SystemExit("--operator names the person running this.")
    target = from_settings(get_settings())
    if target is None:
        raise SystemExit("VB_ARCHIVE_DIR and VB_ARCHIVE_KEY_DIR must be set: the archive store says what was removed.")
    eng = create_engine(owner_url())
    try:
        done = _run(eng, *target, a)
    except KeysOutstanding as exc:
        raise SystemExit(str(exc)) from None
    except PermissionError as exc:
        raise SystemExit(f"This account may not use {exc.filename}: it must be in the group that owns the archive "
                         "folders (docs/DEPLOY.md, First install).") from None
    except Refused as exc:
        raise SystemExit(f"Refused: {exc} Run again with --check to see what is left.") from None
    finally:
        eng.dispose()
    sys.exit(0 if done else 1)


if __name__ == "__main__":
    main()

"""After a restore: has the database come back to before a removal? (slice16 spec §17 R4, §18 S3, Q-83, Q-85; schema §6,
§12.6.) The archive store is not rolled back with the database, so it remembers what the database has forgotten:

- a tombstone `<instance>/purged/<project_id>` whose project is in the database again: the removal was undone, and a
  client whose data was destroyed is readable again;
- an id in the store above the database's id counter: the next new project, baseline or removal request would take
  the number, and so the file and key names, of an old one.

Either way the server refuses to start until the owner has run scripts.repurge (Ben, 2026-12-04). On a database declared
SHARED it also refuses when the archive folders are not set or not there, because then nobody can tell; elsewhere
(local, dev) that is a warning. Reads only, as the app's login."""
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from services import archive_store, instance

log = logging.getLogger(__name__)

TOMBSTONE = re.compile(r"^([0-9]+)$")
BASELINE_FILE = re.compile(r"^([0-9]+)(\.signoff)?(\.r[0-9]+)?\.json\.enc$")
PROJECT_FILE = re.compile(r"^project-([0-9]+)\.json\.enc$")
COUNTED = ("project", "baseline", "project_purge")          # the ids that appear in the store's names


class RestoreNotFinished(RuntimeError):
    pass


@dataclass(frozen=True)
class Tombstone:
    instance_id: str
    project_id: int
    purge_id: int
    kind: str
    executed_at: datetime

    @property
    def name(self) -> str:
        return f"{self.instance_id}/purged/{self.project_id}"


@dataclass(frozen=True)
class Counter:
    table: str
    next_id: int
    highest_used: int                                        # the highest id the store has seen


@dataclass
class Findings:
    undone: list[Tombstone] = field(default_factory=list)    # removed once, in the database again
    behind: list[Counter] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)      # tombstones nobody can act on: IS looks at them
    unrecorded: list[tuple[int, int]] = field(default_factory=list)   # (request, project) removed, but no tombstone

    @property
    def warning(self) -> str:
        """M4: no reason to stop, but a later restore to before these removals would not be noticed."""
        return "; ".join(f"removal {i} of project {p} has no record in the archive store: run python -m "
                         f"scripts.purge_project {i} --keys-only" for i, p in self.unrecorded)

    @property
    def clear(self) -> bool:
        return not (self.undone or self.behind or self.unreadable)

    def __str__(self) -> str:
        out = [f"project {t.project_id} was removed (request {t.purge_id}, {t.executed_at:%Y-%m-%d}) and is in the "
               "database again" for t in self.undone]
        out += [f"the next {c.table} would be number {c.next_id}, but the archive store already holds number "
                f"{c.highest_used}" for c in self.behind]
        out += [f"the removal record {n} cannot be read" for n in self.unreadable]
        return "; ".join(out)


def _tombstones(store, ids: list[str]) -> tuple[list[Tombstone], list[str]]:
    found, bad = [], []
    for i in ids:
        for obj in store.names(f"{i}/purged/"):
            m = TOMBSTONE.match(obj.rsplit("/", 1)[1])
            if m is None:                                    # `<project_id>.keys-destroyed`, a DELETE_ARCHIVE's marker
                continue
            try:
                t = json.loads(store.get(obj))
                found.append(Tombstone(i, int(m[1]), int(t["project_purge_id"]), str(t["purge_kind"]),
                                       datetime.fromisoformat(t["executed_at"])))
            except (ValueError, KeyError, TypeError, OSError):
                bad.append(obj)
    return found, bad


def _highest_ids(store, keys, ids: list[str], tombs: list[Tombstone]) -> dict[str, int]:
    projects = {t.project_id for t in tombs}
    purges, baselines = {t.purge_id for t in tombs}, set()
    for i in ids:
        projects |= set(keys.project_ids(i))
        for p in store.project_ids(i):
            projects.add(p)
            for obj in store.names(f"{i}/{p}/"):
                leaf = obj.rsplit("/", 1)[1]
                if m := BASELINE_FILE.match(leaf):
                    baselines.add(int(m[1]))
                elif m := PROJECT_FILE.match(leaf):
                    purges.add(int(m[1]))
    return {t: max(s, default=0) for t, s in zip(COUNTED, (projects, baselines, purges))}


def sequence(c: Session | Connection, table: str) -> str:
    return c.scalar(text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": f"public.{table}", "c": f"{table}_id"})


def next_id(c: Session | Connection, table: str) -> int:
    return c.scalar(text(f"SELECT last_value + CASE WHEN is_called THEN 1 ELSE 0 END FROM {sequence(c, table)}"))


def find(c: Session | Connection, store, keys, ids: list[str]) -> Findings:
    """`ids`: this database's instance id and every prior one (S6): a re-stamped copy still answers for the names its
    data was written under."""
    tombs, bad = _tombstones(store, ids)
    alive = set(c.scalars(text("SELECT project_id FROM project WHERE project_id = ANY(:p)"),
                          {"p": [t.project_id for t in tombs]}))
    highest = _highest_ids(store, keys, ids, tombs)
    behind = [Counter(t, n, highest[t]) for t in COUNTED if (n := next_id(c, t)) <= highest[t]]
    known = {t.project_id for t in tombs} | {int(n.rsplit("/", 1)[1]) for n in bad}
    done = c.execute(text("SELECT project_purge_id, project_id FROM project_purge WHERE purge_kind = 'DELETE' "
                          "AND executed_at IS NOT NULL ORDER BY project_purge_id")).all()
    return Findings([t for t in tombs if t.project_id in alive], behind, bad,
                    [(r.project_purge_id, r.project_id) for r in done if r.project_id not in known])


def not_there(c: Session | Connection, store, keys, ids: list[str]) -> str | None:
    """Why the configured folders cannot be this database's store, or None."""
    for root in (store.root, keys.root):
        if not root.is_dir():
            return f"{root} is not a folder on this host"
    used = c.scalar(text("SELECT EXISTS (SELECT 1 FROM baseline_archive WHERE written_at IS NOT NULL) "
                         "OR EXISTS (SELECT 1 FROM project_purge WHERE executed_at IS NOT NULL)"))
    if used and not any((store.root / i).is_dir() for i in ids):
        return f"{store.root} holds no folder for instance {ids[0]}: the wrong archive folder?"
    return keys_not_there(c, store, keys, ids[0])


def keys_not_there(c: Session | Connection, store, keys, instance_id: str) -> str | None:
    """M2: files were written under this instance's keys, yet the key folder holds not one of them: it is not mounted, or
    it is lost. Going on would make second keys under the same names, and record a removed project's key as "already
    gone" while the real one lives on. A removed project's key is gone by design, so it is not missed."""
    used = c.scalars(text("SELECT DISTINCT project_id FROM baseline_archive WHERE written_at IS NOT NULL "
                          "AND key_ref LIKE :k"), {"k": f"vb-{instance_id}-proj-%"}).all()
    used = [p for p in used if not store.exists(f"{instance_id}/purged/{p}")]
    if used and not set(used) & set(keys.project_ids(instance_id)):
        return f"{keys.root} holds none of the keys the archive files were written with: is the key folder mounted?"
    return None


def check_startup(db: Session, settings) -> None:
    row = instance.current(db)
    shared = row.installation_kind == "SHARED"
    ids = [row.instance_id, *row.prior_instance_ids]
    target = archive_store.from_settings(settings)
    try:
        _check(db, target, ids, shared)
    except PermissionError as exc:
        raise RestoreNotFinished(f"The web server's account may not read {exc.filename}: give the archive folders to the "
                                 "group it shares with the operator (docs/DEPLOY.md, First install)") from exc


def _check(db: Session, target, ids: list[str], shared: bool) -> None:
    why = "VB_ARCHIVE_DIR and VB_ARCHIVE_KEY_DIR are not set" if target is None else not_there(db, *target, ids)
    if why:
        if shared:
            raise RestoreNotFinished(f"{why}. On a shared installation the server starts only when it can check that "
                                     "no removed project has come back (docs/DEPLOY.md, After a restore)")
        log.warning("%s: baseline files stay owed, and a restore that brought a removed project back would not be "
                    "noticed", why)
    if target is None:
        return
    found = find(db, *target, ids)
    if found.warning:
        log.warning("%s", found.warning)
    if not found.clear:
        raise RestoreNotFinished(f"This database was restored to before a removal: {found}. The owner runs python -m "
                                 "scripts.repurge before the server may start (docs/DEPLOY.md, After a restore)")

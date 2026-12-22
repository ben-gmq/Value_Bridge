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
    return Findings([t for t in tombs if t.project_id in alive], behind, bad)


def not_there(c: Session | Connection, store, keys, ids: list[str]) -> str | None:
    """Why the configured folders cannot be this database's store, or None."""
    for root in (store.root, keys.root):
        if not root.is_dir():
            return f"{root} is not a folder on this host"
    used = c.scalar(text("SELECT EXISTS (SELECT 1 FROM baseline_archive WHERE written_at IS NOT NULL) "
                         "OR EXISTS (SELECT 1 FROM project_purge WHERE executed_at IS NOT NULL)"))
    if used and not any((store.root / i).is_dir() for i in ids):
        return f"{store.root} holds no folder for instance {ids[0]}: the wrong archive folder?"
    return None


def check_startup(db: Session, settings) -> None:
    row = instance.current(db)
    shared = row.installation_kind == "SHARED"
    ids = [row.instance_id, *row.prior_instance_ids]
    target = archive_store.from_settings(settings)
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
    if not found.clear:
        raise RestoreNotFinished(f"This database was restored to before a removal: {found}. The owner runs python -m "
                                 "scripts.repurge before the server may start (docs/DEPLOY.md, After a restore)")

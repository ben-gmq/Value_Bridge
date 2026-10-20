"""Running a purge (slice16_schema §7, §8, §12.4–§12.6; spec §10 criteria 6–12, 14; §17 R5, R12; §18 S1, S2; Q-71).

Owner-side only: `scripts/purge_project.py` calls `execute` with a connection as vb_owner. The app never imports this.

One REPEATABLE READ transaction per removal:
1. lock the project; the request is open, approved by a second admin ≥ 24 h ago (the database re-checks it on every
   frozen row through fn_purge_allows); the operator typed `<client_code>/<project_code>`; the executor is a live
   platform admin and not the requester; then the transaction-local setting names the project (sara L2: refused if
   one is already set);
2. classify every table in `public` (R12): DELETE (a `project_id` column, or a foreign key onto a DELETE table),
   KEEP or NO_PROJECT_DATA (hand lists) — an unlisted table, or a NO_PROJECT_DATA table holding a `project_id` or a
   direct key onto `project` / `baseline`, stops the purge;
3. count before: per DELETE table, the project's rows and all rows;
4. delete children first in the catalog's order (one statement per table; tables in a key cycle — project and its
   code overrides — in one statement of chained CTEs), each statement's count equal to the project's count (R5);
5. prove: no row of the project left in any table with a `project_id`, and every total fell by exactly the project's
   count (a larger fall means another project lost rows); record the keys, mark the request executed, audit
   PROJECT_PURGED (project_id NULL, counts and codes only); commit.
After commit (`destroy_keys`): the tombstone first, then each key of this instance is destroyed and proven gone on a
stored file of the project; a key named under another instance id is left recorded as outstanding (S2).

Any failure before commit rolls everything back and leaves the request open; the database's own guards
(fn_purge_scope, fn_purge_must_finish) refuse a wrong scope or a half purge even if this code were wrong."""
import getpass
import hashlib
import json
import re
import socket
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from models.baseline import SHADOWED
from services import instance, project_archive
from services.archive_store import ArchiveStore, KeyMissing, ProjectKeys, tombstone_name

KEEP = frozenset({"project_purge", "project_purge_key"})
NO_PROJECT_DATA = frozenset({"alembic_version", "app_user", "client", "program", "program_member",
                             "project_template_component", "vb_instance"})
SHADOW_TABLES = frozenset(f"baseline_{t}" for t in SHADOWED)


class PurgeRefused(RuntimeError):
    """Nothing was deleted: the reason is the message (no client text)."""


class PurgeIncomplete(RuntimeError):
    """sara H1: the database part committed — the project IS removed — but a step after it (tombstone, keys, files)
    stopped. `finish` completes it; the operator is never told "nothing deleted"."""


@dataclass
class Plan:
    order: list[list[str]]                                  # groups, children first; a group of 2+ is one statement
    predicate: dict[str, str]                               # table → WHERE clause naming :p
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)   # table → (project rows, all rows)


# ---- classification and order (R12) ---------------------------------------------------------------------------------
def _tables(c: Connection) -> set[str]:
    return set(c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars())


def _with_project_id(c: Connection) -> set[str]:
    return set(c.execute(text(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
        "USING (table_schema, table_name) WHERE c.table_schema = 'public' AND c.column_name = 'project_id' "
        "AND t.table_type = 'BASE TABLE'")).scalars())


def _foreign_keys(c: Connection) -> list[tuple[str, str, list[str], list[str]]]:
    """(child, parent, child columns, parent columns) for every key in `public`."""
    rows = c.execute(text(
        "SELECT conrelid::regclass::text, confrelid::regclass::text, "
        "ARRAY(SELECT a.attname FROM unnest(conkey) WITH ORDINALITY k(n, i) "
        "      JOIN pg_attribute a ON a.attrelid = conrelid AND a.attnum = k.n ORDER BY k.i), "
        "ARRAY(SELECT a.attname FROM unnest(confkey) WITH ORDINALITY k(n, i) "
        "      JOIN pg_attribute a ON a.attrelid = confrelid AND a.attnum = k.n ORDER BY k.i) "
        "FROM pg_constraint WHERE contype = 'f' AND connamespace = 'public'::regnamespace")).all()
    return [(ch, pa, list(cc), list(pc)) for ch, pa, cc, pc in rows]


def classify(c: Connection) -> tuple[set[str], list[tuple[str, str, list[str], list[str]]]]:
    """The DELETE set, or PurgeRefused naming the table that breaks the rule."""
    tables, with_pid, fks = _tables(c), _with_project_id(c), _foreign_keys(c)
    both = KEEP & NO_PROJECT_DATA
    if both:
        raise PurgeRefused(f"tables listed twice: {sorted(both)}")
    delete = (with_pid - KEEP) | {"project"}
    grew = True
    while grew:                                             # a table keyed onto a DELETE table goes with its parent
        new = {ch for ch, pa, _, _ in fks if pa in delete and ch != pa and ch not in KEEP | NO_PROJECT_DATA} - delete
        delete |= new
        grew = bool(new)
    for t in sorted(tables - delete - KEEP - NO_PROJECT_DATA):
        raise PurgeRefused(f"table {t} is in neither the delete set, KEEP nor NO_PROJECT_DATA")
    for t in sorted(NO_PROJECT_DATA & tables):
        if t in with_pid or any(ch == t and pa in ("project", "baseline") for ch, pa, _, _ in fks):
            raise PurgeRefused(f"table {t} is listed as holding no project data but has a project_id or a key onto "
                               f"project / baseline")
    return delete, fks


def _groups(delete: set[str], fks) -> list[list[str]]:
    """Strongly connected groups of the key graph among `delete` (self-references ignored), children first."""
    parents = {t: {pa for ch, pa, _, _ in fks if ch == t and pa in delete and pa != t} for t in delete}
    index, low, stack, on, out, n = {}, {}, [], set(), [], [0]

    def visit(v):                                           # Tarjan: emits a group after all it points at
        index[v] = low[v] = n[0]
        n[0] += 1
        stack.append(v)
        on.add(v)
        for w in sorted(parents[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            g = []
            while True:
                w = stack.pop()
                on.discard(w)
                g.append(w)
                if w == v:
                    break
            out.append(sorted(g))
    for v in sorted(delete):
        if v not in index:
            visit(v)
    return list(reversed(out))                              # Tarjan emits parents first; children go first


def _predicates(delete: set[str], with_pid: set[str], fks) -> dict[str, str]:
    pred: dict[str, str] = {}
    for t in delete:
        if t in SHADOW_TABLES:                              # the shadow's project_id is a nullable copy (A-16-5)
            pred[t] = "baseline_id IN (SELECT baseline_id FROM public.baseline WHERE project_id = :p)"
        elif t in with_pid:
            pred[t] = "project_id = :p"
    left = delete - set(pred)
    while left:
        done = set()
        for t in sorted(left):
            via = [(pa, cc, pc) for ch, pa, cc, pc in fks if ch == t and pa in pred]
            if via:
                pa, cc, pc = sorted(via)[0]                 # a composite key matches as a row: (a, b) IN (...)
                pred[t] = f"({', '.join(cc)}) IN (SELECT {', '.join(pc)} FROM public.{pa} WHERE {pred[pa]})"
                done.add(t)
        if not done:
            raise PurgeRefused(f"no rule finds the project's rows in {sorted(left)}")
        left -= done
    return pred


def plan(c: Connection, project_id: int) -> Plan:
    delete, fks = classify(c)
    p = Plan(order=_groups(delete, fks), predicate=_predicates(delete, _with_project_id(c), fks))
    for t in sorted(delete):
        n_p = c.execute(text(f"SELECT count(*) FROM public.{t} WHERE {p.predicate[t]}"), {"p": project_id}).scalar()
        n_t = c.execute(text(f"SELECT count(*) FROM public.{t}")).scalar()
        p.counts[t] = (n_p, n_t)
    return p


# ---- the transaction ------------------------------------------------------------------------------------------------
def _request(c: Connection, project_purge_id: int):
    r = c.execute(text("SELECT pp.*, cl.client_code AS live_client_code FROM public.project_purge pp "
                       "JOIN public.client cl ON cl.client_id = pp.client_id "
                       "WHERE pp.project_purge_id = :i FOR UPDATE OF pp"), {"i": project_purge_id}).mappings().first()
    if r is None:
        raise PurgeRefused("no such purge request")
    return r


def _live_admin(c: Connection, email: str):
    return c.execute(text("SELECT app_user_id FROM public.app_user WHERE lower(email) = lower(:e) "
                          "AND is_active AND is_platform_admin"), {"e": email}).scalar()


def check(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str, lend: bool = True) -> dict:
    """Step 1 — every refusal before anything is deleted (criterion 6). Returns the request and the executor's id.
    `lend=False` (the ARCHIVE's file step, before the file is recorded) stops short of setting the purge setting."""
    req = _request(c, project_purge_id)
    if req["purge_kind"] not in ("DELETE", "ARCHIVE"):
        raise PurgeRefused("a DELETE_ARCHIVE removes no database rows; it is run with --delete-archive")
    if req["cancelled_at"] is not None or req["executed_at"] is not None:
        raise PurgeRefused("the request is not open")
    if req["approved_at"] is None:
        raise PurgeRefused("the request has no second admin's approval")
    executor = _live_admin(c, executor_email)
    if executor is None:
        raise PurgeRefused("the executor is not a live platform admin")
    if executor == req["requested_by_user_id"]:
        raise PurgeRefused("the requester cannot execute their own request")
    if confirm_text is not None and confirm_text != f"{req['live_client_code']}/{req['project_code']}":
        raise PurgeRefused("the typed <client_code>/<project_code> does not match the request")
    if c.execute(text("SELECT 1 FROM public.project WHERE project_id = :p FOR UPDATE"),
                 {"p": req["project_id"]}).first() is None:
        raise PurgeRefused("the project does not exist")
    if (c.execute(text("SELECT coalesce(current_setting('vb.purge_project_id', true), '')")).scalar() or "") != "":
        raise PurgeRefused("a purge setting is already present on this connection")
    if not lend:
        return {"req": req, "executor": executor}
    c.execute(text("SELECT set_config('vb.purge_project_id', :p, true)"), {"p": str(req["project_id"])})
    if not c.execute(text("SELECT fn_purge_allows(:p)"), {"p": req["project_id"]}).scalar():
        raise PurgeRefused("the database refuses this purge: not approved 24 hours ago, or the project file is not "
                           "recorded (ARCHIVE)")
    return {"req": req, "executor": executor}


def _delete(c: Connection, p: Plan, project_id: int) -> dict[str, int]:
    done: dict[str, int] = {}
    for group in p.order:
        if len(group) == 1:
            t = group[0]
            got = {t: c.execute(text(f"DELETE FROM public.{t} WHERE {p.predicate[t]}"), {"p": project_id}).rowcount}
        else:
            ctes = ", ".join(f"d{i} AS (DELETE FROM public.{t} WHERE {p.predicate[t]} RETURNING 1)"
                             for i, t in enumerate(group))
            sel = ", ".join(f"(SELECT count(*) FROM d{i})" for i in range(len(group)))
            got = dict(zip(group, c.execute(text(f"WITH {ctes} SELECT {sel}"), {"p": project_id}).one()))
        for t, n in got.items():
            if n != p.counts[t][0]:
                raise PurgeRefused(f"{t}: deleted {n} rows, counted {p.counts[t][0]} — rolled back")
            done[t] = n
    return done


def _prove(c: Connection, p: Plan, project_id: int) -> None:
    for t in _with_project_id(c) - KEEP:
        if c.execute(text(f"SELECT count(*) FROM public.{t} WHERE project_id = :p"), {"p": project_id}).scalar():
            raise PurgeRefused(f"{t} still holds rows of the project — rolled back")
    for t, (n_p, n_t) in p.counts.items():
        now = c.execute(text(f"SELECT count(*) FROM public.{t}")).scalar()
        if now != n_t - n_p:
            raise PurgeRefused(f"{t}: total fell from {n_t} to {now}, the project had {n_p} — rolled back")


def _key_names(c: Connection, project_id: int, keys: ProjectKeys) -> dict[str, list[str]]:
    """The computed name always, plus every name a file of the project used, with the versions seen (§3.3)."""
    names: dict[str, set[str]] = {keys.key_name(project_id): set()}
    refs = c.execute(text("SELECT key_ref FROM public.baseline_archive WHERE project_id = :p AND key_ref IS NOT NULL "
                          "UNION SELECT archive_key_ref FROM public.project_purge WHERE project_id = :p "
                          "AND archive_key_ref IS NOT NULL"), {"p": project_id}).scalars()
    for ref in refs:
        names.setdefault(ref.rpartition("@")[0], set()).add(ref)
    return {n: sorted(r) for n, r in names.items()}


def _proof_files(c: Connection, project_id: int) -> list[tuple[str, str]]:
    return [tuple(r) for r in c.execute(text(
        "SELECT object_name, key_ref FROM public.baseline_archive WHERE project_id = :p AND object_name IS NOT NULL "
        "ORDER BY object_name"), {"p": project_id}).all()]


def execute(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str, keys: ProjectKeys,
            dry_run: bool = False) -> dict:
    """Steps 1–5 on `c` (an owner connection, no transaction open). Commits unless dry_run; returns the record the
    key step and the operator need. Raises PurgeRefused with everything rolled back. A dry run may omit the typed
    code (sara M2: the operator sees the counts before typing it); a real run never."""
    if confirm_text is None and not dry_run:
        raise PurgeRefused("the typed <client_code>/<project_code> is required")
    c.execution_options(isolation_level="REPEATABLE READ")
    tx = c.begin()
    try:
        ok = check(c, project_purge_id, confirm_text, executor_email, lend=not dry_run)
        req, pid = ok["req"], ok["req"]["project_id"]
        p = plan(c, pid)
        key_names = _key_names(c, pid, keys)
        proof = _proof_files(c, pid)
        if dry_run:
            tx.rollback()
            return {"dry_run": True, "counts": {t: n for t, (n, _) in p.counts.items() if n}, "keys": key_names}
        counts = _delete(c, p, pid)
        _prove(c, p, pid)
        for name, refs in key_names.items():
            c.execute(text("INSERT INTO public.project_purge_key (project_purge_id, key_name, key_refs) "
                           "VALUES (:i, :n, :r)"), {"i": project_purge_id, "n": name, "r": refs})
        c.execute(text("UPDATE public.project_purge SET executed_at = now(), executed_by_user_id = :u, "
                       "backups_age_out_on = ((now() AT TIME ZONE 'Asia/Bangkok')::date + interval '13 months')::date, "
                       "updated_by = :u, row_version = row_version + 1 WHERE project_purge_id = :i"),
                  {"u": ok["executor"], "i": project_purge_id})
        detail = {"project_purge_id": project_purge_id, "purged_project_id": pid, "purge_kind": req["purge_kind"],
                  "client_code": req["live_client_code"], "project_code": req["project_code"], "reason": req["reason"],
                  "requested_by_user_id": req["requested_by_user_id"], "approved_by_user_id": req["approved_by_user_id"],
                  "waived_24h_by_repurge_of": req["repurge_of_purge_id"],
                  "counts": {t: n for t, n in sorted(counts.items()) if n}, "os_user": getpass.getuser(),
                  "host": socket.gethostname()}
        c.execute(text("INSERT INTO public.audit_event (event_type, app_user_id, target_table, target_id, detail) "
                       "VALUES ('PROJECT_PURGED', :u, 'project_purge', :i, CAST(:d AS jsonb))"),
                  {"u": ok["executor"], "i": project_purge_id, "d": json.dumps(detail)})
        executed_at = c.execute(text("SELECT executed_at FROM public.project_purge WHERE project_purge_id = :i"),
                                {"i": project_purge_id}).scalar()
        tx.commit()
    except Exception:
        if tx.is_active:
            tx.rollback()
        raise
    return {"project_purge_id": project_purge_id, "project_id": pid, "purge_kind": req["purge_kind"],
            "executed_at": executed_at, "executor": ok["executor"], "counts": counts, "proof_files": proof}


# ---- after commit: the tombstone, then the keys (§7 step 6, S2) ----------------------------------------------------
def write_tombstone(store: ArchiveStore, instance_id: str, done: dict) -> None:
    name = tombstone_name(instance_id, done["project_id"])
    body = json.dumps({"project_purge_id": done["project_purge_id"], "purge_kind": done["purge_kind"],
                       "executed_at": done["executed_at"].isoformat()}, sort_keys=True).encode()
    if not store.exists(name):
        store.put_once(name, body)


def _ours(name: str, keys: ProjectKeys) -> bool:
    """sara M1: exactly this instance's key name — an instance id may hold '-', so a prefix test would take
    `vb-uat-2-proj-5` for instance `uat`."""
    return re.fullmatch(rf"vb-{re.escape(keys.instance_id)}-proj-\d+", name) is not None


def _stored_refs(store: ArchiveStore, keys: ProjectKeys, project_id: int) -> dict[str, str]:
    """object name → key ref, for every stored file of the project under this instance (the proof candidates)."""
    out = {}
    for obj in store.names(f"{keys.instance_id}/{int(project_id)}/"):
        try:
            out[obj] = json.loads(store.get(obj))["key_ref"]
        except (ValueError, KeyError):
            continue
    return out


def _destroy_one(store: ArchiveStore, keys: ProjectKeys, name: str, refs: dict[str, str]) -> tuple[bool, str | None]:
    """Destroy every version of one key, then prove it on a stored file that used it: the wrapped data key no longer
    opens. (was_present, proof object or None when no file used it)."""
    was_present = keys.destroy(name) > 0
    for obj, ref in sorted(refs.items()):
        if ref.rpartition("@")[0] == name:
            try:
                keys.unwrap(ref, json.loads(store.get(obj))["wrapped_data_key"])
            except KeyMissing:
                return was_present, obj
            raise PurgeIncomplete(f"{obj} still opens after its key was destroyed")
    return was_present, None


def destroy_keys(c: Connection, store: ArchiveStore, keys: ProjectKeys, done: dict) -> dict:
    """DELETE only (an ARCHIVE keeps its keys, AR-9). Each key of this instance: destroyed, then proven on one stored
    file of the project that no longer decrypts. Keys named under another instance are left outstanding (S2).
    Safe to run again: only keys not yet recorded destroyed are taken."""
    out = {"destroyed": [], "outstanding": []}
    rows = c.execute(text("SELECT key_name FROM public.project_purge_key WHERE project_purge_id = :i "
                          "AND destroyed_at IS NULL ORDER BY key_name"), {"i": done["project_purge_id"]}).scalars().all()
    if c.in_transaction():                                  # the read above began one; each record commits alone
        c.rollback()
    refs = _stored_refs(store, keys, done["project_id"])
    for name in rows:
        if not _ours(name, keys):
            out["outstanding"].append(name)
            continue
        was_present, proof = _destroy_one(store, keys, name, refs)
        with c.begin():
            c.execute(text("UPDATE public.project_purge_key SET destroyed_at = now(), was_present = :w, "
                           "destroyed_by_purge_id = :i, proof_object_name = :o, row_version = row_version + 1 "
                           "WHERE project_purge_id = :i AND key_name = :n"),
                      {"w": was_present, "i": done["project_purge_id"], "o": proof, "n": name})
        out["destroyed"].append(name)
    if out["destroyed"]:
        with c.begin():
            c.execute(text("INSERT INTO public.audit_event (event_type, app_user_id, target_table, target_id, detail) "
                           "VALUES ('PURGE_KEYS_DESTROYED', :u, 'project_purge', :i, CAST(:d AS jsonb))"),
                      {"u": done["executor"], "i": done["project_purge_id"],
                       "d": json.dumps({"keys": out["destroyed"], "outstanding": out["outstanding"]})})
    return out


def write_project_file(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str,
                       store: ArchiveStore, keys: ProjectKeys, instance_id: str) -> dict | None:
    """ARCHIVE only, its own transaction before the purge (spec §15a (2)): the same checks, then the project file is
    built, verified, stored, verified as stored, and recorded on the request with PURGE_ARCHIVE_WRITTEN. Nothing is
    deleted here; a refusal records nothing. Returns None for a DELETE, or when the file is already recorded."""
    c.execution_options(isolation_level="REPEATABLE READ")
    tx = c.begin()
    try:
        ok = check(c, project_purge_id, confirm_text, executor_email, lend=False)
        req = ok["req"]
        if req["purge_kind"] != "ARCHIVE":
            tx.rollback()
            return None
        if req["archive_object_name"] is not None:          # sara M4: a re-run re-verifies the recorded file
            name = req["archive_object_name"]
            blob = store.get(name) if store.exists(name) else b""
            got = project_archive.verify_file(blob, keys, name) if blob else {"ok": False, "first_mismatch": "missing"}
            if not got["ok"] or len(blob) != req["archive_byte_size"] or \
                    hashlib.sha256(blob).hexdigest() != req["archive_sha256"].strip():
                raise PurgeRefused(f"the recorded project file no longer verifies ({got['first_mismatch'] or 'size or sha256'})")
            tx.rollback()
            return None
        if not c.execute(text("SELECT approved_at <= now() - interval '24 hours' OR repurge_of_purge_id IS NOT NULL "
                              "FROM public.project_purge WHERE project_purge_id = :i"), {"i": project_purge_id}).scalar():
            raise PurgeRefused("an ARCHIVE runs only 24 hours after its approval")    # sara L6: before any file
        delete, fks = classify(c)
        rec = project_archive.write(c, req, _predicates(delete, _with_project_id(c), fks), store, keys, instance_id)
        c.execute(text("UPDATE public.project_purge SET archive_object_name = :n, archive_sha256 = :h, "
                       "archive_byte_size = :s, archive_key_ref = :k, updated_by = :u, row_version = row_version + 1 "
                       "WHERE project_purge_id = :i"),
                  {"n": rec["object_name"], "h": rec["sha256"], "s": rec["byte_size"], "k": rec["key_ref"],
                   "u": ok["executor"], "i": project_purge_id})
        c.execute(text("INSERT INTO public.audit_event (event_type, app_user_id, target_table, target_id, detail) "
                       "VALUES ('PURGE_ARCHIVE_WRITTEN', :u, 'project_purge', :i, CAST(:d AS jsonb))"),
                  {"u": ok["executor"], "i": project_purge_id,
                   "d": json.dumps({"purged_project_id": req["project_id"], "object_name": rec["object_name"],
                                    "byte_size": rec["byte_size"]})})
        tx.commit()
    except project_archive.ArchiveRefused as exc:
        if tx.is_active:
            tx.rollback()
        raise PurgeRefused(str(exc)) from None
    except Exception:
        if tx.is_active:
            tx.rollback()
        raise
    return rec


def run(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str, store: ArchiveStore,
        keys: ProjectKeys, instance_id: str) -> dict:
    """The whole flow: (ARCHIVE) the project file; the purge transaction; the tombstone; (DELETE) the keys.
    sara H1: anything that fails after the commit raises PurgeIncomplete — the project IS removed — and `finish`
    completes it."""
    if confirm_text is None:
        raise PurgeRefused("the typed <client_code>/<project_code> is required")
    write_project_file(c, project_purge_id, confirm_text, executor_email, store, keys, instance_id)
    done = execute(c, project_purge_id, confirm_text, executor_email, keys)
    try:
        write_tombstone(store, instance_id, done)
        done["keys"] = destroy_keys(c, store, keys, done) if done["purge_kind"] == "DELETE" else {"held": True}
    except Exception as exc:                                # noqa: BLE001 — every post-commit failure is resumable
        if c.in_transaction():
            c.rollback()
        raise PurgeIncomplete(f"project {done['project_id']} is removed, but the {type(exc).__name__} after the "
                              f"commit left its tombstone or keys unfinished: run --finish") from exc
    return done


def finish(c: Connection, project_purge_id: int, executor_email: str, store: ArchiveStore, keys: ProjectKeys,
           instance_id: str) -> dict:
    """sara H1/L7: complete an executed request whose after-commit steps stopped — the tombstone (ARCHIVE, DELETE),
    the keys (DELETE), the files (DELETE_ARCHIVE). Each step is idempotent; nothing is deleted from the database."""
    with c.begin():
        req = _request(c, project_purge_id)
        if req["executed_at"] is None:
            raise PurgeRefused("the request has not executed: nothing to finish")
        executor = _live_admin(c, executor_email)
        if executor is None:
            raise PurgeRefused("the executor is not a live platform admin")
    done = {"project_purge_id": project_purge_id, "project_id": req["project_id"], "purge_kind": req["purge_kind"],
            "executed_at": req["executed_at"], "executor": executor}
    try:
        if req["purge_kind"] == "DELETE_ARCHIVE":
            if req["files_deleted_at"] is None:
                done["files_deleted"] = _delete_archive_files(c, store, instance_id, done)
            return done
        write_tombstone(store, instance_id, done)
        done["keys"] = destroy_keys(c, store, keys, done) if req["purge_kind"] == "DELETE" else {"held": True}
    except PurgeIncomplete:
        raise
    except Exception as exc:                                # noqa: BLE001
        if c.in_transaction():
            c.rollback()
        raise PurgeIncomplete(f"finishing request {project_purge_id} stopped ({type(exc).__name__}); run --finish "
                              f"again") from exc
    return done


def require_instance(c: Connection):
    with Session(bind=c) as s:
        inst = instance.require(s)
        s.expunge(inst)
    if c.in_transaction():
        c.rollback()
    return inst


# ---- DELETE_ARCHIVE: the held archive's keys, then its files (schema §12.6; AR-9; criterion 23) -------------------
def _check_delete_archive(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str) -> dict:
    req = _request(c, project_purge_id)
    if req["purge_kind"] != "DELETE_ARCHIVE":
        raise PurgeRefused("not a DELETE_ARCHIVE request")
    if req["cancelled_at"] is not None or req["executed_at"] is not None:
        raise PurgeRefused("the request is not open")
    if req["approved_at"] is None:
        raise PurgeRefused("the request has no second admin's approval")
    if not c.execute(text("SELECT approved_at <= now() - interval '24 hours' FROM public.project_purge "
                          "WHERE project_purge_id = :i"), {"i": project_purge_id}).scalar():
        raise PurgeRefused("a DELETE_ARCHIVE runs only 24 hours after its approval")
    executor = _live_admin(c, executor_email)
    if executor is None:
        raise PurgeRefused("the executor is not a live platform admin")
    if executor == req["requested_by_user_id"]:
        raise PurgeRefused("the requester cannot execute their own request")
    # sara M5 (interim for U6): both parties still live platform admins, and two exist, before any key is touched —
    # the database re-checks it only at execution, after the keys are gone.
    live = c.execute(text("SELECT count(*) FILTER (WHERE app_user_id IN (:r, :a)), count(*) FROM public.app_user "
                          "WHERE is_active AND is_platform_admin"),
                     {"r": req["requested_by_user_id"], "a": req["approved_by_user_id"]}).one()
    if live[0] < 2 or live[1] < 2:
        raise PurgeRefused("both parties must still be live platform admins, and two must exist (S7, AR-5)")
    if confirm_text != f"{req['live_client_code']}/{req['project_code']}":
        raise PurgeRefused("the typed <client_code>/<project_code> does not match the request")
    return {"req": req, "executor": executor}


def _delete_archive_files(c: Connection, store: ArchiveStore, instance_id: str, done: dict) -> int:
    """Delete every stored file of the project under this instance (the tombstones stay), then record it once. Run
    again by --finish after a stop part-way, it deletes what is left and records that count (files already deleted
    by the stopped run are not counted — their keys were destroyed first, so none of them could be read anyway)."""
    files = store.names(f"{instance_id}/{int(done['project_id'])}/")
    for obj in files:
        store.delete(obj)
    with c.begin():
        c.execute(text("UPDATE public.project_purge SET files_deleted_at = now(), files_deleted_count = :n, "
                       "row_version = row_version + 1 WHERE project_purge_id = :i"),
                  {"n": len(files), "i": done["project_purge_id"]})
        c.execute(text("INSERT INTO public.audit_event (event_type, app_user_id, target_table, target_id, detail) "
                       "VALUES ('PURGE_ARCHIVE_DELETED', :u, 'project_purge', :i, CAST(:d AS jsonb))"),
                  {"u": done["executor"], "i": done["project_purge_id"],
                   "d": json.dumps({"purged_project_id": done["project_id"], "files_deleted": len(files)})})
    return len(files)


def run_delete_archive(c: Connection, project_purge_id: int, confirm_text: str, executor_email: str,
                       store: ArchiveStore, keys: ProjectKeys, instance_id: str) -> dict:
    """Marker first (a restore then re-purges as DELETE), then each key of this instance destroyed and proven on a
    stored file, then the request executed (the guard refuses while a key is left), then the files deleted. A stop
    after the first key raises PurgeIncomplete; running it again (keys) or --finish (files) completes it."""
    with c.begin():
        ok = _check_delete_archive(c, project_purge_id, confirm_text, executor_email)
    req, pid = ok["req"], ok["req"]["project_id"]
    marker = tombstone_name(instance_id, pid) + ".keys-destroyed"
    if not store.exists(marker):
        store.put_once(marker, json.dumps({"project_purge_id": project_purge_id,
                                           "archive_purge_id": req["archive_purge_id"]}, sort_keys=True).encode())
    refs = _stored_refs(store, keys, pid)
    names = c.execute(text("SELECT key_name FROM public.project_purge_key WHERE project_purge_id = :a "
                           "AND destroyed_at IS NULL ORDER BY key_name"), {"a": req["archive_purge_id"]}).scalars().all()
    if c.in_transaction():
        c.rollback()
    outstanding = [n for n in names if not _ours(n, keys)]
    if outstanding:                                         # before any key is destroyed: nothing half done
        raise PurgeRefused(f"keys named under another instance are left: {outstanding}; run this on that instance")
    destroyed = []
    done = {"project_purge_id": project_purge_id, "project_id": pid, "executor": ok["executor"]}
    try:
        for name in names:
            was_present, proof = _destroy_one(store, keys, name, refs)
            with c.begin():
                c.execute(text("UPDATE public.project_purge_key SET destroyed_at = now(), was_present = :w, "
                               "destroyed_by_purge_id = :d, proof_object_name = :o, row_version = row_version + 1 "
                               "WHERE project_purge_id = :a AND key_name = :n"),
                          {"w": was_present, "d": project_purge_id, "o": proof, "a": req["archive_purge_id"], "n": name})
            destroyed.append(name)
        with c.begin():
            c.execute(text("UPDATE public.project_purge SET executed_at = now(), executed_by_user_id = :u, "
                           "updated_by = :u, row_version = row_version + 1 WHERE project_purge_id = :i"),
                      {"u": ok["executor"], "i": project_purge_id})
            c.execute(text("INSERT INTO public.audit_event (event_type, app_user_id, target_table, target_id, detail) "
                           "VALUES ('PURGE_KEYS_DESTROYED', :u, 'project_purge', :i, CAST(:d AS jsonb))"),
                      {"u": ok["executor"], "i": project_purge_id,
                       "d": json.dumps({"purged_project_id": pid, "archive_purge_id": req["archive_purge_id"],
                                        "keys": destroyed})})
        n = _delete_archive_files(c, store, instance_id, done)
    except PurgeIncomplete:
        raise
    except Exception as exc:                                # noqa: BLE001
        if c.in_transaction():
            c.rollback()
        if not destroyed:
            raise
        raise PurgeIncomplete(f"keys {destroyed} of project {pid} are destroyed, but the run stopped "
                              f"({type(exc).__name__}): run it again, or --finish once it has executed") from exc
    return {"project_purge_id": project_purge_id, "project_id": pid, "keys": destroyed, "files_deleted": n}

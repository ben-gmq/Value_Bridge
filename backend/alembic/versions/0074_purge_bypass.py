"""The scoped purge bypass (slice16_schema §4, §12.4; spec §17 R1, AR-4 Q-75) — the one change to law 2.

fn_purge_allows(project_id) is true only when all of these hold: the session and current role are both the owner;
the transaction-local setting `vb.purge_project_id` names exactly this project; and that project has an open request
of kind ARCHIVE or DELETE, approved by a second platform admin at least 24 hours ago (or a Q-85 re-purge, which waives
the 24 h only), and for an ARCHIVE with its verified project file already recorded. DELETE_ARCHIVE never lends it.
It answers true or false, never NULL: with the setting unset a NULL would read as "not refused" in a NOT test.

Asked by four places, each for DELETE only — no role can ever UPDATE a frozen row:
- every `baseline_*` shadow: its trigger is re-pointed, read from the catalog (every trigger on a `baseline_%` table
  calling fn_reject_modification), to fn_reject_modification_purgeable, which looks the project up on the header;
- `baseline` and `baseline_archive`: their guards keep INSERT/UPDATE unchanged and stop firing on DELETE; a new
  BEFORE DELETE trigger (fn_reject_delete_purgeable) raises the same message unless the purge allows the row;
- `project_purge_key`: an INSERT must also be inside that purge (fn_project_purge_key_in_purge).
fn_reject_modification itself is untouched: `audit_event` (until 0075) and anything else stay unconditional.

Narrowing the purge itself (design-auditor, 2026-10-20):
- fn_purge_scope, BEFORE DELETE on every table with a project_id (shadows and project_purge excepted): while the
  setting is set, a row of another project — or of none — raises (D1). Inert otherwise.
- fn_purge_must_finish, a deferred constraint trigger on the same tables and the shadows: a DELETE made under the
  setting commits only when the project row is gone and its ARCHIVE/DELETE request is executed (P1).
- project_purge.repurge_tombstone_at: the Q-85 link that waives the 24 h needs the tombstone's removal time, and the
  project must predate it, so a reused project id cannot waive the wait (P2).
- the 0072 and 0073 guards get a pinned search path (sara L7, S1).

Downgrade: refused once any ARCHIVE or DELETE has executed (it must not re-arm guards under a half-run purge) or a
re-purge link is recorded; else every trigger is restored as it was.

Revision ID: 0074
Revises: 0073
"""
from alembic import op
import sqlalchemy as sa

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None

HEADER_MSG = "DELETE on baseline is not allowed: a baseline is never removed"
ARCHIVE_MSG = "DELETE on baseline_archive is not allowed: an archive record goes only with its baseline"


def _shadow_triggers(func: str) -> list[tuple[str, str]]:
    rows = op.get_bind().execute(sa.text(
        "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
        "JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE NOT t.tgisinternal AND n.nspname = 'public' AND c.relname LIKE 'baseline\\_%' AND p.proname = :f "
        "ORDER BY 1"), {"f": func}).all()
    for table, _ in rows:
        has = op.get_bind().execute(sa.text(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t "
            "AND column_name = 'baseline_id'"), {"t": table}).first()
        if has is None:
            raise RuntimeError(f"{table} carries the frozen-row trigger but no baseline_id: classify it first")
    return [(t, g) for t, g in rows]


def _repoint(table: str, trigger: str, func: str) -> None:
    op.execute(f"DROP TRIGGER {trigger} ON {table}")
    op.execute(f"CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {func}()")


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION fn_purge_allows(p_project_id bigint) RETURNS boolean
        LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
          SELECT coalesce(session_user = 'vb_owner' AND current_user = 'vb_owner'
             AND p_project_id IS NOT NULL
             AND p_project_id::text = current_setting('vb.purge_project_id', true)
             AND EXISTS (SELECT 1 FROM public.project_purge pp WHERE pp.project_id = p_project_id
                          AND pp.purge_kind IN ('ARCHIVE', 'DELETE')
                          AND pp.executed_at IS NULL AND pp.cancelled_at IS NULL
                          AND pp.approved_at IS NOT NULL
                          AND (pp.approved_at <= now() - interval '24 hours' OR pp.repurge_of_purge_id IS NOT NULL)
                          AND (pp.purge_kind = 'DELETE' OR pp.archive_object_name IS NOT NULL)), false) $$
    """)
    op.execute("""
        CREATE FUNCTION fn_reject_modification_purgeable() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
          IF TG_OP = 'DELETE' AND public.fn_purge_allows(
               (SELECT b.project_id FROM public.baseline b WHERE b.baseline_id = OLD.baseline_id)) THEN
            RETURN OLD;
          END IF;
          RAISE EXCEPTION '% on % is not allowed: the row is immutable', TG_OP, TG_TABLE_NAME
            USING ERRCODE = 'restrict_violation';
        END $$
    """)
    op.execute("""
        CREATE FUNCTION fn_reject_delete_purgeable() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
          IF public.fn_purge_allows(OLD.project_id) THEN
            RETURN OLD;
          END IF;
          RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'restrict_violation';
        END $$
    """)
    op.execute("""
        CREATE FUNCTION fn_project_purge_key_in_purge() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
          IF NOT public.fn_purge_allows(
               (SELECT pp.project_id FROM public.project_purge pp WHERE pp.project_purge_id = NEW.project_purge_id)) THEN
            RAISE EXCEPTION 'keys are recorded only inside the purge of their project'
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NEW;
        END $$
    """)

    for table, trigger in _shadow_triggers("fn_reject_modification"):
        _repoint(table, trigger, "fn_reject_modification_purgeable")

    op.execute("DROP TRIGGER trg_baseline_header_guard ON baseline")
    op.execute("CREATE TRIGGER trg_baseline_header_guard BEFORE UPDATE ON baseline "
               "FOR EACH ROW EXECUTE FUNCTION fn_baseline_header_guard()")
    op.execute(f"CREATE TRIGGER trg_baseline_delete BEFORE DELETE ON baseline "
               f"FOR EACH ROW EXECUTE FUNCTION fn_reject_delete_purgeable('{HEADER_MSG}')")

    op.execute("DROP TRIGGER trg_baseline_archive_guard ON baseline_archive")
    op.execute("CREATE TRIGGER trg_baseline_archive_guard BEFORE INSERT OR UPDATE ON baseline_archive "
               "FOR EACH ROW EXECUTE FUNCTION fn_baseline_archive_guard()")
    op.execute(f"CREATE TRIGGER trg_baseline_archive_delete BEFORE DELETE ON baseline_archive "
               f"FOR EACH ROW EXECUTE FUNCTION fn_reject_delete_purgeable('{ARCHIVE_MSG}')")

    op.execute("CREATE TRIGGER trg_project_purge_key_in_purge BEFORE INSERT ON project_purge_key "
               "FOR EACH ROW EXECUTE FUNCTION fn_project_purge_key_in_purge()")

    # design-auditor D1: while the setting names a project, no DELETE on any table with a project_id may touch a row
    # of another project or of none (a global code) — a wrong WHERE in the script raises instead of deleting. Inert
    # when the setting is unset, so the app's two DELETE grants and the test wipe are untouched. Shadows are excluded
    # (their project_id is a nullable copy; they ask the header), and project_purge is never deleted.
    op.execute("""
        CREATE FUNCTION fn_purge_scope() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        DECLARE p text := coalesce(current_setting('vb.purge_project_id', true), '');
        BEGIN
          IF p <> '' AND OLD.project_id IS DISTINCT FROM p::bigint THEN
            RAISE EXCEPTION 'DELETE on % is outside the purge of project %', TG_TABLE_NAME, p
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN OLD;
        END $$
    """)
    # design-auditor P1: a DELETE made under the setting commits only if the purge finished — the project row is
    # gone and its request is executed — so a script that swallows its own error, or a hand session, cannot commit
    # half a purge. Checked at commit (deferred), where the transaction-local setting is still visible.
    op.execute("""
        CREATE FUNCTION fn_purge_must_finish() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        DECLARE p text := coalesce(current_setting('vb.purge_project_id', true), '');
        BEGIN
          IF p <> '' AND (EXISTS (SELECT 1 FROM public.project WHERE project_id = p::bigint)
                          OR NOT EXISTS (SELECT 1 FROM public.project_purge WHERE project_id = p::bigint
                                          AND executed_at IS NOT NULL AND purge_kind IN ('ARCHIVE', 'DELETE'))) THEN
            RAISE EXCEPTION 'rows of project % were deleted but its purge did not finish: rolled back', p
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NULL;
        END $$
    """)
    for table in _guarded_tables():
        if table not in _shadows():
            op.execute(f"CREATE TRIGGER trg_purge_scope BEFORE DELETE ON {table} "
                       f"FOR EACH ROW EXECUTE FUNCTION fn_purge_scope()")
        op.execute(f"CREATE CONSTRAINT TRIGGER trg_purge_must_finish AFTER DELETE ON {table} "
                   f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fn_purge_must_finish()")

    # design-auditor P2: the Q-85 re-purge link waives the 24 h only for a genuine restore — the owner records the
    # tombstone's executed_at with it, and the project must predate that removal (a reused id never does); a linked
    # request still present here must be of the same project. Set once, both together, never changed.
    op.add_column("project_purge", sa.Column("repurge_tombstone_at", sa.DateTime(timezone=True)))
    op.create_check_constraint("ck_pp_repurge_pair", "project_purge",
                               "(repurge_of_purge_id IS NULL) = (repurge_tombstone_at IS NULL)")
    op.execute("""
        CREATE FUNCTION fn_project_purge_repurge_guard() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
          IF NEW.repurge_tombstone_at IS NOT DISTINCT FROM OLD.repurge_tombstone_at
             AND NEW.repurge_of_purge_id IS NOT DISTINCT FROM OLD.repurge_of_purge_id THEN
            RETURN NEW;
          END IF;
          IF OLD.repurge_of_purge_id IS NOT NULL OR OLD.repurge_tombstone_at IS NOT NULL
             OR NEW.repurge_of_purge_id = NEW.project_purge_id
             OR NOT EXISTS (SELECT 1 FROM public.project WHERE project_id = NEW.project_id
                             AND created_at < NEW.repurge_tombstone_at)
             OR EXISTS (SELECT 1 FROM public.project_purge WHERE project_purge_id = NEW.repurge_of_purge_id
                         AND project_id <> NEW.project_id) THEN
            RAISE EXCEPTION 'a re-purge names a removal of this project that happened after it was created (Q-85)'
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER trg_project_purge_repurge BEFORE UPDATE ON project_purge "
               "FOR EACH ROW EXECUTE FUNCTION fn_project_purge_repurge_guard()")

    # sara L7 / design-auditor S1: the 0072 and 0073 guards read unqualified tables; pin their search path so a
    # temporary table cannot stand in for `project` or `project_purge`.
    for fn in ("fn_project_purge_guard", "fn_project_purge_key_guard"):
        op.execute(f"ALTER FUNCTION {fn}() SET search_path = pg_catalog, public, pg_temp")


def _shadows() -> set[str]:
    return {t for t, _ in _shadow_triggers("fn_reject_modification_purgeable")}


def _guarded_tables() -> list[str]:
    """Every table with a project_id column (project_purge excepted) plus every shadow."""
    rows = op.get_bind().execute(sa.text(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
        "USING (table_schema, table_name) WHERE c.table_schema = 'public' AND c.column_name = 'project_id' "
        "AND t.table_type = 'BASE TABLE' AND c.table_name <> 'project_purge'")).scalars().all()
    return sorted(set(rows) | _shadows() | {"project"})


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM project_purge WHERE executed_at IS NOT NULL "
               "AND purge_kind IN ('ARCHIVE', 'DELETE')) THEN "
               "RAISE EXCEPTION 'a purge has executed: downgrade refused'; END IF; END $$")
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM project_purge WHERE repurge_tombstone_at IS NOT NULL) THEN "
               "RAISE EXCEPTION 're-purge links are recorded: downgrade refused'; END IF; END $$")
    for fn in ("fn_project_purge_guard", "fn_project_purge_key_guard"):
        op.execute(f"ALTER FUNCTION {fn}() RESET search_path")
    op.execute("DROP TRIGGER trg_project_purge_repurge ON project_purge")
    op.execute("DROP FUNCTION fn_project_purge_repurge_guard()")
    op.drop_constraint("ck_pp_repurge_pair", "project_purge")
    op.drop_column("project_purge", "repurge_tombstone_at")
    for (table, trigger) in op.get_bind().execute(sa.text(
            "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "WHERE t.tgname IN ('trg_purge_scope', 'trg_purge_must_finish')")).all():
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
    op.execute("DROP FUNCTION fn_purge_must_finish()")
    op.execute("DROP FUNCTION fn_purge_scope()")
    op.execute("DROP TRIGGER trg_project_purge_key_in_purge ON project_purge_key")

    op.execute("DROP TRIGGER trg_baseline_archive_delete ON baseline_archive")
    op.execute("DROP TRIGGER trg_baseline_archive_guard ON baseline_archive")
    op.execute("CREATE TRIGGER trg_baseline_archive_guard BEFORE INSERT OR UPDATE OR DELETE ON baseline_archive "
               "FOR EACH ROW EXECUTE FUNCTION fn_baseline_archive_guard()")

    op.execute("DROP TRIGGER trg_baseline_delete ON baseline")
    op.execute("DROP TRIGGER trg_baseline_header_guard ON baseline")
    op.execute("CREATE TRIGGER trg_baseline_header_guard BEFORE UPDATE OR DELETE ON baseline "
               "FOR EACH ROW EXECUTE FUNCTION fn_baseline_header_guard()")

    for table, trigger in _shadow_triggers("fn_reject_modification_purgeable"):
        _repoint(table, trigger, "fn_reject_modification")

    op.execute("DROP FUNCTION fn_project_purge_key_in_purge()")
    op.execute("DROP FUNCTION fn_reject_delete_purgeable()")
    op.execute("DROP FUNCTION fn_reject_modification_purgeable()")
    op.execute("DROP FUNCTION fn_purge_allows(bigint)")

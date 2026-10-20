"""The restore drill (slice16_spec §1a, §15.3; §17 R20; criterion 155) — before first client use, then once a year.

    ./venv/bin/python -m scripts.archive_drill --file NAME --side-url URL

Decrypts one stored file (a baseline file or a project file), checks it in Python, then loads every frozen table it
holds into TEMPORARY tables on a side database and recomputes every row hash and the digest there in SQL — so the
file is proven readable without this app's Python, by PostgreSQL alone. Temporary tables vanish with the session:
nothing is left in the side database (R20). The result is audited ARCHIVE_DRILL (ids and pass/fail only).
Exit 0 when both checks pass."""
import argparse
import sys

from sqlalchemy import create_engine, text

from database import SessionLocal
from services import archive, audit, freeze_set, instance, project_archive
from services.archive_store import open_local

ROW_HASH = ("encode(sha256(convert_to(concat_ws(:sep, {parts}), 'UTF8')), 'hex')")


def _scope_files(plain: dict) -> list[dict]:
    if plain.get("format") == project_archive.FORMAT:
        return [f["plain"] for f in plain["baselines"] if f["plain"]["part"] == "SCOPE"]
    return [plain] if plain.get("part") == "SCOPE" else []


def sql_check(side, scope: dict) -> str | None:
    """Recompute one baseline's row hashes and digest in SQL on `side`; None when all match."""
    lines = []
    for i, t in enumerate(scope["tables"]):
        cols = [f"c{j}" for j in range(len(t["hashed_columns"]))]
        tmp = f"drill_{i}"
        side.execute(text(f"CREATE TEMP TABLE {tmp} (source_id bigint, content_hash text"
                          + "".join(f", {c} text" for c in cols) + ") ON COMMIT DROP"))
        for r in t["rows"]:
            vals = {"s": r["source_id"], "h": r["content_hash"],
                    **{c: r["columns"][n] for c, n in zip(cols, t["hashed_columns"])}}
            side.execute(text(f"INSERT INTO {tmp} VALUES (:s, :h" + "".join(f", :{c}" for c in cols) + ")"), vals)
        parts = ", ".join(f"coalesce(char_length({c})::text || ':' || {c}, :null)" for c in cols) or "''"
        bad = side.execute(text(f"SELECT source_id FROM {tmp} WHERE {ROW_HASH.format(parts=parts)} <> content_hash "
                                f"ORDER BY source_id LIMIT 1"),
                           {"sep": freeze_set.SEP, "null": freeze_set.NULL_SENTINEL}).scalar()
        if bad is not None:
            return f"{t['table']} source_id {bad}"
        agg = side.execute(text(f"SELECT coalesce(string_agg(source_id::text || ':' || content_hash, ',' "
                                f"ORDER BY source_id), '') FROM {tmp}")).scalar()
        lines.append(f"{t['table']}={agg}")
    got = side.execute(text("SELECT encode(sha256(convert_to(:t, 'UTF8')), 'hex')"), {"t": "\n".join(lines)}).scalar()
    return None if got == scope["content_digest"] else "digest"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", required=True, metavar="NAME")
    ap.add_argument("--side-url", required=True, help="a database used only for the drill (temporary tables)")
    args = ap.parse_args(argv)
    with SessionLocal() as db:
        inst = instance.require(db)
        store, keys = open_local(inst.instance_id)
        blob = store.get(args.file)
        is_project = "/project-" in args.file
        py = (project_archive.verify_file if is_project else archive.verify_file)(blob, keys, args.file)
        plain = (project_archive.open_file if is_project else archive.open_file)(blob, keys)[1] if py["ok"] else None
        sql = "not run"
        if plain is not None:
            eng = create_engine(args.side_url)
            try:
                with eng.begin() as side:
                    sql = next((m for m in (sql_check(side, s) for s in _scope_files(plain)) if m), None) or "ok"
            finally:
                eng.dispose()
        ok = py["ok"] and sql == "ok"
        audit.record(db, "ARCHIVE_DRILL", detail={"object_name": args.file, "python": py["first_mismatch"] or "ok",
                                                  "sql": sql, "ok": ok})
        db.commit()
    print(f"{args.file}: python {py['first_mismatch'] or 'ok'}; sql {sql}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

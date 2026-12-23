"""Which database migrations a release still has to run. Reads the files only: no database, no app import.
    python3 pending_migrations.py <versions folder> <current revision, or none>
    python3 pending_migrations.py <versions folder> head      the newest revision of this release
Prints one line per pending migration, oldest first, and below it the lines of its upgrade() that
remove something (SQL kept in a constant or a helper is not seen). Exit 3: the
database is at a revision this release does not know (a newer version, or another history)."""
import ast
import re
import sys
from pathlib import Path

REMOVES = re.compile(r"op\.drop_|\bDROP (TABLE|COLUMN|CONSTRAINT|VIEW)\b|\bTRUNCATE\b|\bDELETE FROM\b", re.I)


def read(folder: Path) -> dict[str, tuple[str | None, Path, list[str]]]:
    """revision -> (the one before it, file, statements in upgrade() that remove something)."""
    out = {}
    for path in sorted(folder.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        names, removes = {}, []
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                names.update({t.id: node.value.value for t in node.targets if isinstance(t, ast.Name)})
            elif isinstance(node, ast.FunctionDef) and node.name == "upgrade":
                body = (ast.get_source_segment(source, node) or "").splitlines()
                removes = [line.strip() for line in body if REMOVES.search(line)]
        if "revision" in names:
            out[names["revision"]] = (names.get("down_revision"), path, removes)
    return out


def chain(migrations: dict) -> list[str]:
    """Oldest first. VB's history is one straight line (CLAUDE.md, Parallel sessions); anything else stops here."""
    after = {}
    for rev, (before, _, _) in migrations.items():
        if before in after:
            raise SystemExit(f"Two migrations follow {before}: {after[before]} and {rev}.")
        after[before] = rev
    line, at = [], None
    while at in after:
        at = after[at]
        line.append(at)
    if len(line) != len(migrations):
        raise SystemExit("The migrations do not form one straight line.")
    return line


def main() -> None:
    migrations = read(Path(sys.argv[1]))
    line, current = chain(migrations), sys.argv[2]
    if current == "head":
        print(line[-1])
        return
    if current != "none" and current not in line:
        print(f"The database is at revision {current}, which this release does not contain.", file=sys.stderr)
        raise SystemExit(3)
    for rev in line[line.index(current) + 1 if current != "none" else 0:]:
        _, path, removes = migrations[rev]
        print(path.stem)
        for statement in removes:
            print(f"    removes: {statement}")


if __name__ == "__main__":
    main()

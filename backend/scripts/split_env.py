"""Move the owner database login out of backend/.env into backend/.env.owner (VB-011). Run once from backend/ on every
checkout whose .env was made before the split:
    ./venv/bin/python -m scripts.split_env
Moves MIGRATION_DATABASE_URL and TEST_MIGRATION_DATABASE_URL, whole lines, commented-out ones too, and touches nothing
else. It prints key names,
never a value. Both files end readable only by the account that
ran it: on a server, then give .env back to the web server (docs/DEPLOY.md, section 3). .env.owner is written before .env is changed, so a stop
half-way loses nothing; running it again finishes, or says there is nothing to move."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BACKEND = Path(__file__).resolve().parents[1]
KEYS = ("MIGRATION_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL")


def _key(line: str) -> str:
    """The setting a line holds; a commented-out one counts too, because its value is just as readable."""
    return line.split("=", 1)[0].lstrip("# \t").removeprefix("export ").strip() if "=" in line else ""


def _replace(path: Path, lines: list[str]) -> None:
    """Whole file or nothing: a private temporary file beside it, then an atomic rename."""
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write("\n".join(lines) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def split(folder: Path = BACKEND) -> list[str]:
    """The key names moved. Refuses when .env.owner already holds a different value for one of them."""
    env, owner = folder / ".env", folder / ".env.owner"
    if not env.exists():
        raise SystemExit("There is no .env here.")
    lines = env.read_text().splitlines()
    moving = [ln for ln in lines if _key(ln) in KEYS]
    if not moving:
        return []
    kept = owner.read_text().splitlines() if owner.exists() else ["# The owner database login: migrations and the "
                                                                  "operator's jobs only, never the web server (VB-011)."]
    for ln in moving:
        if ln.lstrip().startswith("#"):                     # an old value kept as a comment: moved as it stands
            kept += [] if ln in kept else [ln]
            continue
        there = [k for k in kept if _key(k) == _key(ln) and not k.lstrip().startswith("#")]
        if there and there != [ln]:
            raise SystemExit(f".env.owner already holds another {_key(ln)}: settle by hand which one is right. "
                             "Nothing was changed.")
        if not there:
            kept.append(ln)
    _replace(owner, kept)
    _replace(env, [ln for ln in lines if _key(ln) not in KEYS])
    return [_key(ln) for ln in moving]


def main() -> None:
    moved = split()
    print(f"Moved to .env.owner: {', '.join(moved)}." if moved else "Nothing to move: .env holds no owner login.")


if __name__ == "__main__":
    main()

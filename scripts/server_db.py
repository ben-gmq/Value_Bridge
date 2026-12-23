"""The deploy scripts' small database jobs, on the server. The login is read from the settings file, never from the
command line, and never printed.
    server_db.py write-env <template values on stdin>      builds one connection address (see first_install.sh)
    server_db.py revision  <settings file> <key>           the migration the database is at, or "none"
    server_db.py check     <settings file> <key> <login>   refuses a database that is not set up as docs/DEPLOY.md asks
    server_db.py ready     <settings file> <key>           stamp / kind / admins, for a first install that is run again
    server_db.py dump      <settings file> <key> <file>    pg_dump"""
import os
import re
import sys
from urllib.parse import quote


def engine(path: str, key: str):
    from dotenv import dotenv_values
    from sqlalchemy import create_engine
    url = dotenv_values(path).get(key)
    if not url:
        raise SystemExit(f"{key} is not in {path}")
    return create_engine(url, hide_parameters=True)


def write_env() -> None:
    """stdin: login, password, host, port, database — one per line. Out: the address, every part safe to embed."""
    login, password, host, port, name = sys.stdin.read().split("\n")[:5]
    print(f"postgresql+psycopg://{quote(login, safe='')}:{quote(password, safe='')}@{host}:{port}/{quote(name, safe='')}")


def scalar(c, sql: str, **values):
    from sqlalchemy import text
    return c.scalar(text(sql), values)


def revision(path: str, key: str) -> None:
    with engine(path, key).connect() as c:
        if scalar(c, "SELECT to_regclass('public.alembic_version')") is None:
            print("none")
        else:
            print(scalar(c, "SELECT version_num FROM public.alembic_version") or "none")


def check(path: str, key: str, login: str) -> None:
    from sqlalchemy.exc import OperationalError
    try:
        with engine(path, key).connect() as c:
            name = scalar(c, "SELECT current_database()")
            who = scalar(c, "SELECT session_user")
            problems = []
            if who != login:
                problems.append(f"the login is {who}, it must be exactly {login}")
            if int(scalar(c, "SHOW server_version_num")) < 160000:
                problems.append("PostgreSQL must be version 16 or newer")
            if scalar(c, "SHOW server_encoding") != "UTF8":
                problems.append("the database must be UTF8")
            if re.fullmatch(r"vb_(.*_)?test_db", name):
                problems.append(f"{name} is a test database's name: the audit protections would be off")
            if scalar(c, "SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname = session_user"):
                problems.append(f"{who} must not be an administrator login")
            owner = scalar(c, "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = current_database()")
            if owner != "vb_owner":
                problems.append(f"the database belongs to {owner}, it must belong to vb_owner")
            if login == "vb_app":
                if scalar(c, "SELECT has_database_privilege(session_user, current_database(), 'TEMP')"):
                    problems.append("vb_app may make temporary tables (TEMP): take that right away")
                if scalar(c, "SELECT has_schema_privilege(session_user, 'public', 'CREATE')"):
                    problems.append("vb_app may create objects in schema public: take that right away")
            elif not scalar(c, "SELECT has_schema_privilege(session_user, 'public', 'CREATE')"):
                problems.append("vb_owner cannot create tables in schema public")
    except OperationalError as exc:
        raise SystemExit(f"{login} cannot sign in to the database: {str(exc.orig).splitlines()[0]}") from None
    if problems:
        raise SystemExit("The database is not ready: " + "; ".join(problems) + ". See deploy/db_setup.sql.")
    print(f"{login} signs in to {name}")


def ready(path: str, key: str) -> None:
    with engine(path, key).connect() as c:
        row = scalar(c, "SELECT instance_id || ' ' || coalesce(installation_kind, 'UNDECLARED') FROM vb_instance")
        admins = scalar(c, "SELECT count(*) FROM app_user WHERE is_active AND is_platform_admin")
        backdating = scalar(c, "SELECT fn_backdating_allowed()")
        test_db = scalar(c, "SELECT fn_is_test_database()")
    print(f"{row or '- -'} {admins} {'BACKDATING' if backdating or test_db else 'ok'}")


def dump(path: str, key: str, target: str) -> None:
    url = engine(path, key).url
    env = {**os.environ, "PGHOST": url.host or url.query.get("host", ""), "PGPORT": str(url.port or 5432),
           "PGUSER": url.username or "", "PGPASSWORD": url.password or "", "PGDATABASE": url.database or ""}
    os.umask(0o077)
    os.execvpe("pg_dump", ["pg_dump", "--no-password", "--format=custom", f"--file={target}"], env)


if __name__ == "__main__":
    {"write-env": write_env, "revision": revision, "check": check, "ready": ready, "dump": dump}[
        sys.argv[1]](*sys.argv[2:])

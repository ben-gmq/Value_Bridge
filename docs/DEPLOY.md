# Value Bridge — deploy and restore guide

**For:** Fortience IS, who run the server, and the two platform admins, who approve.
**Covers:** first install, updates, scheduled jobs, backups, removing a project, and what to do after a restore.
**Not here:** why the rules exist (design §6.6 and §15; `docs/slice16_archive_purge_spec.md`). One-off steps of past
slices for a database that already holds projects are in `CLAUDE.md`, "First time on a machine".

Run every command from `backend/`, one at a time, and read its output before the next one.

## 1. Who holds what

| Login or file | Who has it | Used for |
|---|---|---|
| `vb_app` (`DATABASE_URL` in `backend/.env`) | the web server | everything the app does; it cannot delete business data |
| `vb_owner` (`MIGRATION_DATABASE_URL` in `backend/.env.owner`) | the IS operator's own account only | migrations and the operator jobs |
| Archive files (`VB_ARCHIVE_DIR`) | the web server and the operator | one encrypted file per baseline, and the record of each removed project |
| Archive keys (`VB_ARCHIVE_KEY_DIR`) | the web server and the operator | one key per project; destroying it makes the project's files unreadable for good |

- **The owner login must be named exactly `vb_owner`.** The database guards check that name. Under any other name every
  removal fails with "the row is immutable".
- **The web server must not be able to read `.env.owner`.** Run the web server under its own operating-system account;
  give `.env.owner` to the operator's account, mode 600. The server refuses to start on a shared installation if it can
  read that file, and anywhere if the owner login is in its environment or its `.env`.
- The operator's account also needs to read `.env`.

## 2. First install

1. **Database** (PostgreSQL 16, by the database administrator): create the logins `vb_owner` and `vb_app` and a database
   owned by `vb_owner`. `vb_app` needs CONNECT only: no TEMP on the database, no CREATE on schema `public`. Do **not** use
   `scripts/bootstrap_local_db.sh`; it is for a developer's machine.
2. **Folders:** create the archive file folder and the archive key folder. Both outside the code, neither inside the
   other. The server refuses anything else, and on a shared installation it refuses if they do not exist.
3. **Settings:** copy `.env.example` to `.env` and `.env.owner.example` to `.env.owner` and fill them in. In `.env` also set
   `VB_INSTANCE_ID` (a short name for this installation, such as `ftc-prod-1`), `VB_ARCHIVE_DIR`, `VB_ARCHIVE_KEY_DIR`,
   and `FRONTEND_URL` (the real https address). Keep `ALLOW_FIRST_RUN_SETUP=false`.
4. **Tables and lists**
   - `./venv/bin/alembic upgrade head`
   - `./venv/bin/python -m seeds.seed_code_master`
   - `./venv/bin/python -m seeds.seed_project_templates`
   - `./venv/bin/python -m seeds.seed_control_rules`
5. **Identity**
   - `./venv/bin/python -m scripts.stamp_instance <VB_INSTANCE_ID> --operator "<your name>"`
   - `./venv/bin/python -m scripts.instance_settings --declare-kind SHARED --operator "<your name>"` — this cannot be
     undone; from here every removal and every new admin needs two people.
6. **The first two admins**, each typing their own password:
   - `./venv/bin/python -m seeds.create_admin --email <admin 1> --name "<name>" --operator "<your name>"`
   - `./venv/bin/python -m seeds.create_admin --email <admin 2> --name "<name>" --operator "<your name>" --actor-email <admin 1>`
7. **First-launch scope:**
   `./venv/bin/python -m scripts.apply_launch_scope --actor-email <admin 1> --operator "<your name>"`
8. **Check before starting:** in the database, `SELECT fn_backdating_allowed()` must be false.
9. **Start the web server**, then set up the scheduled jobs (section 4) and rehearse one restore (section 7) before any
   client data goes in.

## 3. Updating an installation

1. Stop the web server and take a database backup.
2. **Once, on an installation from before the login split:** `./venv/bin/python -m scripts.split_env` moves the owner
   login from `.env` to `.env.owner`. Then give `.env.owner` to the operator's account.
3. Install the new version, then `./venv/bin/alembic upgrade head`, `seeds.seed_code_master`,
   `seeds.seed_project_templates`, and `seeds.seed_control_rules --actor-email <admin>`. All are safe to run again.
4. Start the web server. If it stops, its last line says what to do.

## 4. Scheduled jobs

Each ends with exit code 1 when something needs a person; the scheduler must report that.

| Job | How often |
|---|---|
| `python -m scripts.purge_import_rows` | daily |
| `python -m scripts.write_archives` | daily; writes any baseline file still owed |
| `python -m scripts.weekly_check --actor-email <admin> --operator "<name>"` | weekly; the Removals page warns after 8 days without one |

`write_archives` prints how many files are still owed but does not fail on it: the weekly check reports them.

## 5. Backups

- **Back up the database every night, and the archive file folder.**
- **Never back up the key folder.** Exclude it from every backup, snapshot and sync. Destroying a project's key is what
  makes a removed client's data unreadable; a copy of the key in a backup would undo that. The other side of the rule:
  if the key folder is lost, the archive files cannot be read again. The baselines themselves are still in the database.
- Backups that hold a removed project's rows must expire within 13 months; the removal record states the date.

## 6. Removing a project (by contract)

1. Admin 1 requests it in the app (Administration → Removals); admin 2 approves. Then wait 24 hours.
2. `./venv/bin/python -m scripts.purge_project <request number> --actor-email <admin 2>`
3. Read the list, then type `<client code>/<project code>`. **Answer promptly:** the project stays locked while the prompt
   waits.
4. If a key is listed as outstanding, run the same command again with `--keys-only`.

## 7. After a restore

A restored database may be from before a removal. The removed client's data is then back, although its contract said it
must be gone. The archive folder remembers, so the server compares the two and refuses to start until this is settled.

1. **Restore the database only. Never roll the archive file or key folder back with it.** They are what remembers the
   removals.
2. Leave the web server stopped.
3. `./venv/bin/python -m scripts.repurge --check` says what there is to do and changes nothing. "Nothing to do": go to
   step 6.
4. With both platform admins at the keyboard:
   `./venv/bin/python -m scripts.repurge --operator "<your name>" --requester-email <admin 1> --approver-email <admin 2>`
   - It moves the number counters forward, so no new project, baseline or removal request reuses an old number.
   - Each admin types their **own** password: the one in use at the restore point, if it has changed since.
   - Each project is shown again; type its `<client code>/<project code>`, promptly.
   - The database still requires two different, independent admins, the approver an admin for at least 30 days. Only the
     24-hour wait is skipped, because the removal was already approved once.
5. Run `--check` again. It must say "Nothing to do".
6. **Before users come back, compare the user list with what it should be.** A restore also brings back old passwords,
   people who had left, and admin rights that had been taken away.
7. Start the web server. Tell Ben, and the client contact of any project that was removed again.

If the tool says **"created after removal … call IS"**, a new project has taken an old number. Do not go on: nothing may
be removed until someone has checked which project it is.

**Copying production to a test server:** give the copy its own identity before starting it:
`./venv/bin/python -m scripts.stamp_instance <new id> --operator "<your name>" --restamp`, with its own archive folders. A
copy's record will list production's keys as outstanding. That is correct: a copy can never destroy them.

## 8. When the server will not start

| The last line says | Do this |
|---|---|
| `MIGRATION_DATABASE_URL is in the web server's …` | run `scripts.split_env`, or take it out of the server's environment |
| `DATABASE_URL signs in with the database owner's rights` | point `DATABASE_URL` at `vb_app` |
| `The web server can read .env.owner` | give that file to the operator's account only, mode 600 |
| `VB_ARCHIVE_DIR is inside a code folder`, `must be two separate folders` | move the folders (section 2, step 2) |
| `… are not set`, `is not a folder on this host`, `holds no folder for instance` | the archive folders are missing or not mounted; fix that, never create an empty one in their place |
| `This database was restored to before a removal` | section 7 |
| `VB_INSTANCE_ID is … but this database is stamped …` | the wrong database, or a copy not yet given its own identity |

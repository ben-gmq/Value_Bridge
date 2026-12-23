# Value Bridge — deploy and restore guide

**For:** Fortience IS, who run the server, and the platform admins, who approve.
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
- **The two accounts share one group** (called `vb` below; it holds only these two). Through it both can use the archive
  folders, and the operator can read `.env`. `.env` belongs to the web server's account, group `vb`, mode 640.

## 2. First install

1. **Database** (PostgreSQL 16, by the database administrator): create the logins `vb_owner` and `vb_app` and a database
   owned by `vb_owner`. `vb_app` needs CONNECT only: no TEMP on the database, no CREATE on schema `public`. Do **not** use
   `scripts/bootstrap_local_db.sh`; it is for a developer's machine.
2. **Accounts and folders:** create the web server's account, the operator's account and the group `vb` that holds both.
   Create the archive file folder and the archive key folder, both outside the code, neither inside the other, each with
   `install -d -m 2770 -g vb <folder>`. **The mode matters:** the leading 2 and the group's write right tell the app
   that two accounts work here. Without them each account locks the other out, and a removal stops before its keys are
   destroyed. The server refuses folders inside the code, and on a shared installation it refuses if they do not exist.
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
     undone; from here every removal needs two admins.
6. **The first admin**, typing their own password (more are added later, below):
   `./venv/bin/python -m seeds.create_admin --email <admin 1> --name "<name>" --operator "<your name>"`
7. **First-launch scope:**
   `./venv/bin/python -m scripts.apply_launch_scope --actor-email <admin 1> --operator "<your name>"`
8. **Check before starting:** in the database, `SELECT fn_backdating_allowed()` must be false.
9. **Start the web server**, set up the scheduled jobs (section 4) and rehearse one restore (section 7) with both
   operating-system accounts, before any client data goes in. A removal cannot be rehearsed on this server yet (next).

### The admins

**The server goes live with one platform admin; more are added later (AR-30).** Daily work needs no second admin:
projects, users, settings, imports, baselines, the scheduled jobs and a restore all work with one.

**What does not work until there are four admins:**

| With one admin | To get it back |
|---|---|
| No project can be removed, not even at a client's request: the app refuses the request | admins 2, 3 and 4, then 30 days, then the 24-hour wait of section 6 |
| Nobody can be made an admin in the app: a request needs an independent second admin | admins 2, 3 and 4, made with the operator's commands below |
| The weekly check and `scripts.repurge --check` warn that there are too few admins; the weekly check still ends with exit code 0 | admins 2, 3 and 4 |
| Nobody else can do the admin's work while they are away. A forgotten password is reset by the operator: `./venv/bin/python -m scripts.reset_admin_password --email <admin> --operator "<your name>"` | admin 2 |

**Before a contract that promises removal of the client's data is signed, or at the latest 32 days before the first
removal could be due, make admins 2, 3 and 4.** An approver must have been an admin for 30 days; the database counts
them and nobody can shorten them. Then come the request, the approval and 24 hours.

**Why four:** two admins are independent only if neither made the other: created the account, or asked for the admin
rights. Admin 1 asked for admin 2. The app needs an admin to create an account, and a different one must ask for its
rights, so admin 3 is tied to both. Admins 3 and 4 are the first independent pair.

**Choose admin 2 now, and do not create an account for that person in the app.** Admin 2 is made together with a new
account, and an address can be used only once. Admin 1 cannot ask for the rights of somebody whose account they
created, and at first that is everybody. If the person already has an account, admin 2 must be somebody else or use
another address. Admins 3 and 4 may already have ordinary accounts.

1. The operator makes admin 2, who types their own password:
   `./venv/bin/python -m seeds.create_admin --email <admin 2> --name "<name>" --operator "<your name>" --actor-email <admin 1>`
2. Admin 1 creates the accounts of admins 3 and 4 in the app (Administration → Users), if they have none.
3. Each of the two signs in once and chooses their own password.
4. **Admin 2** asks for the rights of both; the operator records it, once for each:
   `./venv/bin/python -m seeds.owner_grant --email <admin 3> --reason "<why>" --operator "<your name>" --actor-email <admin 2>`
5. `./venv/bin/python -m scripts.repurge --check` names admins 3 and 4 and the day they can remove a project.

If one of admins 3 and 4 leaves, no pair is left: make a new admin the same way at once, and run `--check` again.

## 3. Updating an installation

1. Stop the web server and take a database backup.
2. Install the new version.
3. **Once, on an installation from before the login split:** `./venv/bin/python -m scripts.split_env` moves the owner
   login from `.env` to `.env.owner`. Both files then belong to whoever ran it, mode 600: give `.env.owner` to the
   operator's account, and `.env` back to the web server's account (group `vb`, mode 640). If the archive folders are
   already in use, give them and everything in them to the group `vb`: folders mode 2770, files 440.
4. `./venv/bin/alembic upgrade head` (read what it prints; `CLAUDE.md` says what each line asks), `seeds.seed_code_master`,
   `seeds.seed_project_templates`, and `seeds.seed_control_rules --actor-email <admin>`. All are safe to run again.
5. Start the web server. If it stops, its last line says what to do.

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

1. One admin requests it in the app (Administration → Removals); an independent one approves (section 2, The admins:
   not possible with one admin; at first only admins 3 and 4 can do this for each other). Then wait 24 hours.
2. `./venv/bin/python -m scripts.purge_project <request number> --actor-email <the approver>`
3. Read the list, then type `<client code>/<project code>`. **Answer promptly:** the project stays locked while the prompt
   waits.
4. If a key is listed as outstanding, or the command stopped after "Removed", run it again with `--keys-only`, **the same
   day.** Until it succeeds the archive folder has no record of this removal, so a later restore could bring the client's
   data back unnoticed. The server's log and `scripts.repurge --check` name such a removal.
   If it says the key folder does not hold the key, first check that the folder is mounted. Add `--key-already-gone` only
   if an earlier run destroyed the key and failed before recording it, or the key is known to be lost. The audit log
   records that you said so.

## 7. After a restore

A restored database may be from before a removal. The removed client's data is then back, although its contract said it
must be gone. The archive folder remembers, so the server compares the two and refuses to start until this is settled.

1. **Restore the database only. Never roll the archive file or key folder back with it.** They are what remembers the
   removals.
   Restore a full backup, never the data alone into a ready-made database: a data-only restore gives every audit record
   today's time.
2. Leave the web server stopped, and pause the scheduled jobs (section 4).
3. If the backup is from an older version: `./venv/bin/alembic upgrade head`, and read what it prints.
4. **Compare the user list with what it should be.** A restore also brings back old passwords, people who had left, and
   admin rights that had been taken away. Nobody whose rights were taken away may act in step 6.
5. `./venv/bin/python -m scripts.repurge --check` says what there is to do and changes nothing. It also names the admins
   who can do it together. "Nothing to do": go to step 8.
6. With two of those admins at the keyboard:
   `./venv/bin/python -m scripts.repurge --operator "<your name>" --requester-email <admin> --approver-email <admin>`
   - It moves the number counters forward, so no new project, baseline or removal request reuses an old number.
   - Each admin types their **own** password: the one in use at the restore point, if it has changed since.
   - Each project is shown again; type its `<client code>/<project code>`, promptly.
   - The database still requires two different, independent admins, the approver an admin for at least 30 days. Only the
     24-hour wait is skipped, because the removal was already approved once.
7. Run `--check` again. It must say "Nothing to do".
8. Correct what step 4 found. Start the web server and the scheduled jobs. Tell Ben, and the client contact of any
   project that was removed again.

If `--check` finds something to do and names no pair, the restore point is from before the admins were made or before
their 30 days were over. The server then stays down: choose a later restore point if there is one, and call Ben.

If the tool says **"created after removal … call IS"**, a new project has taken an old number. Do not go on: nothing may
be removed until someone has checked which project it is.

**Copying production to a test server:** never name the copy `vb_test_db` or `vb_<anything>_test_db`: the automatic tests
wipe a database of that name, and the audit protections are off there. `SELECT fn_is_test_database()` must say false.
Give the copy its own identity before starting it:
`./venv/bin/python -m scripts.stamp_instance <new id> --operator "<your name>" --restamp`. Its archive folders are its own:
**a copy of production's file folder,** which holds the record of every removed project, and **a new, empty key folder.**
Never copy the keys. Never make an empty file folder: a removed client's data would then go live on the test server
without a word. A copy's record will list production's keys as outstanding. That is correct: a copy can never destroy them.

## 8. When the server will not start

| The last line says | Do this |
|---|---|
| `MIGRATION_DATABASE_URL is in the web server's …` | run `scripts.split_env`, or take it out of the server's environment |
| `DATABASE_URL signs in with the database owner's rights` | point `DATABASE_URL` at `vb_app` |
| `The web server can read .env.owner` | give that file to the operator's account only, mode 600 |
| `VB_ARCHIVE_DIR is inside a code folder`, `must be two separate folders` | move the folders (section 2, step 2) |
| `… are not set`, `is not a folder on this host`, `holds no folder for instance` | the archive folders are missing or not mounted; fix that, never create an empty one in their place |
| `holds none of the keys …: is the key folder mounted?` | mount it. If the keys are really lost, the old archive files can never be read again (the baselines are still in the database): call Ben, then give the installation a new identity (`scripts.stamp_instance <new id> --operator "<your name>" --restamp`, the same id in `VB_INSTANCE_ID`), so that new keys get new names. Removing a project from before that day then lists its old key as outstanding for good: the key is lost, not hidden |
| `The web server's account may not read …` | the group or mode of the archive folders (section 2, step 2) |
| `This database was restored to before a removal` | section 7 |
| `VB_INSTANCE_ID is … but this database is stamped …` | the wrong database, or a copy not yet given its own identity |

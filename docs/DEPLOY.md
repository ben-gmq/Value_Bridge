# Value Bridge — deploy and restore guide

**For:** Ben, who runs the server and its database for now (AR-31); Fortience IS, who hold the servers and their daily
backup; and the platform admins, who approve.
**Covers:** first install, updates, going back, scheduled jobs, backups, removing a project, and what to do after a restore.
**Not here:** why the rules exist (design §6.6 and §15; `docs/slice16_archive_purge_spec.md`). One-off steps of past
slices for a database that already holds projects are in `CLAUDE.md`, "First time on a machine".

Installing and updating is one command on Ben's computer, `./scripts/deploy.sh`, from the main Value Bridge folder. It
always sends what is on GitHub's `main`, shows what it will do, and asks before anything live changes. Ben runs it and
types the passwords himself; no password is kept on his computer (AR-32).

**A command by hand on the server** (sections 2, 6, 7 and 8), one at a time, reading its output before the next one:

```
cd /opt/vb/current/backend
sudo runuser -u vbops -- ./venv/bin/python -m <the command>
```

## 1. Who holds what

| Login or file | Who has it | Used for |
|---|---|---|
| Database administrator (`sudo -u postgres psql` on the database server) | Ben for now (AR-31), and IS | creating the database, making room for a restored backup |
| `vb_app` (`DATABASE_URL` in `/opt/vb/shared/.env`) | the web server's account, `vbweb` | everything the app does; it cannot delete business data |
| `vb_owner` (`MIGRATION_DATABASE_URL` in `/opt/vb/shared/.env.owner`) | the operator's account, `vbops`, only | migrations and the operator jobs |
| Archive files (`/var/lib/vb/archive`) | both accounts | one encrypted file per baseline, and the record of each removed project |
| Archive keys (`/var/lib/vb/keys`) | both accounts | one key per project; destroying it makes the project's files unreadable for good |
| Backups before an update (`/var/backups/vb`) | the operator's account only | going back; the newest five, none older than 90 days |
| Nightly database backups (`/var/backups/vb/nightly`) | the operator's account only | a restore; the newest 14 |
| Daily Azure Backup of both servers | IS only; Ben cannot change or delete it | the independent safeguard; losing a whole server |

- **Ben is operator of the app and of its database, including administrator rights on the database server, as a
  temporary, written exception (AR-31).** It ends when admins 2 to 4 exist, or before the first contract that promises
  data removal, whichever comes first. Until then nobody checks Ben independently: the one platform admin can also reach
  the database. The independent safeguard is IS's daily Azure Backup, which Ben must not be able to change or delete; the
  nightly backups are Ben's own and are no safeguard against Ben. Nobody else can update or repair the server meanwhile.
- **The owner login must be named exactly `vb_owner`.** The database guards check that name. Under any other name every
  removal fails with "the row is immutable".
- **The web server must not be able to read `.env.owner`.** The install gives that file to `vbops` alone, mode 600. The
  server refuses to start on a shared installation if it can read that file, and anywhere if the owner login is in its
  environment or its `.env`.
- **The two accounts share one group,** `vb`, which holds only these two. Through it both can use the archive folders,
  and the operator can read `.env` (mode 640).

**When the exception ends,** the same day:

1. IS name the new operator, who gets a server login with admin rights; Ben's is taken away, and so are Ben's
   administrator rights on the database server.
2. IS give `vb_owner` a new password, and the new operator writes it into `/opt/vb/shared/.env.owner`. Ben knew the old one.
3. The new operator puts their name in `VB_OPERATOR`: in `/etc/vb/deploy.conf`, and in the `ExecStart` line of
   `/etc/systemd/system/vb-weekly-check.service`, followed by `sudo systemctl daemon-reload`.
4. The new operator runs `./scripts/deploy.sh` from then on, with their own `scripts/deploy.env`.
5. Lilly records the end in `docs/VB_design_history.md` and takes the exception out of this section and design §15.2.

## 2. First install

**Needed first, from IS**

- An internal Linux server with systemd, nginx, Python 3.11 or newer (with `venv`), and `pg_dump` version 16 or newer and
  not older than the database server. It can reach pypi.org.
- A login for Ben with admin rights (sudo), and VPN access.
- The web name, its certificate with the chain, and its key, as files on the server. Value Bridge gets its own name; the
  same name as another app, on another port, is the fallback.
- A free internal port (8003 is proposed) and an open HTTPS port.
- PostgreSQL 16 or newer. Ben runs `deploy/db_setup.sql` once on the database server: copied there with
  `ssh <login@database server> 'cat > db_setup.sql' < deploy/db_setup.sql`, then the command at its top. It creates the two
  logins and the database, and asks for the two passwords. Other apps' databases are there too: touch only our own.
- The daily Azure Backup of section 5.

**Then Ben, on their own computer** (it needs git, ssh and Node.js):

1. `cp scripts/deploy.env.example scripts/deploy.env`, and fill in what IS gave. No password goes in it.
   `VB_INSTANCE_ID` is permanent.
2. The server takes no password: the login is Entra ID and lasts about an hour. Before each `deploy.sh`, VPN on:
   `az login`, then `az ssh config --ip <server> --file ~/.ssh/azure_vm_config --overwrite`. Once, put the line
   `Include ~/.ssh/azure_vm_config` at the top of `~/.ssh/config`. `VB_SSH_TARGET` is `name@fortience.com@<server>`.
3. `./scripts/deploy.sh --check` — is the server reached? It changes nothing.
4. `./scripts/deploy.sh --first-install`. It asks, in this order: `yes` to send the version; the password of the server
   login, if sudo wants it; the passwords of `vb_owner` and `vb_app`; the word `SHARED`; and twice the password Ben will
   sign in with (10 to 200 characters). Nothing appears while a password is typed.
5. Open the web address, sign in, and create one project.
6. **Before any client data goes in,** settle with IS how their Azure Backup leaves out the key folder `/var/lib/vb/keys`
   (section 5, K26W-30).

**Starting with the demo data (AR-34).** To open the server with the made-up projects of the demo environment
(`backend/scripts/local_demo.sh`) instead of an empty app, between `db_setup.sql` and step 4, with the demo stopped:

1. `./backend/scripts/demo_for_server.sh`. It lists every client and project and asks whether all are made up, turns the
   demo's admin account into Ben's, switches the other demo accounts off, asks for the password Ben will sign in with
   (10 to 200 characters), and writes `~/vb-demo.tgz`. It sends nothing.
2. `ssh <VB_SSH_TARGET> 'umask 077; cat > vb-demo.tgz' < ~/vb-demo.tgz`
3. On the web server: `tar -xzf vb-demo.tgz`, then `sudo bash vb-demo/load.sh` (it asks for the password of `vb_owner`),
   then `rm -r vb-demo vb-demo.tgz`.
4. Step 4 above. It finds the admin there already and asks for no sign-in password.

**Client data goes into the same database later.** The demo clients and projects stay beside it, visible to all staff.
Removing a demo project takes the same four admins and waits as any other (below, and section 6); a client entry, like
all other records, is never deleted.

**If it stops,** it says at which step and why. Correct that and run the same command again: what is done is kept, and only
what is missing is asked. It refuses once the install is finished. If the new site would take over another app's address
on the same port, it takes itself out again and says so.

**What it does,** so that nobody has to guess: accounts and folders; one folder per version in `/opt/vb/releases`, with
`/opt/vb/current` pointing at the running one; tables and lists; the installation's identity, declared shared (this cannot
be undone); the first admin; the first-launch scope; the app as a service (`vb-api`); the web site with its security
headers; the scheduled jobs. It refuses a database that allows back-dated audit records. `scripts/bootstrap_local_db.sh`
is for a developer's machine, never for a server.

**The certificate** is replaced by IS under the same file names, then `sudo systemctl reload nginx`.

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

## 3. Updating, and going back

**Updating.** Tell the users first: the app is down for a minute or two, and unsaved typing is lost.

1. `./scripts/deploy.sh` on Ben's computer. It shows what changed since the server's version and asks for `yes`. The new
   version is then prepared next to the running one; nobody notices yet.
2. It lists the database changes the version brings, with the lines it finds that remove something. The list is a help,
   not a proof: Lilly names every removal when a version is released. **If a "removes" line is
   shown that Lilly did not announce, stop there** (type `n`). It asks for `yes`, or for `APPLY` when the database changes.
3. It stops the app, takes a backup and reads it back, changes the database, starts the new version and checks that it
   answers. Read what it prints; `CLAUDE.md` says what each line of a database change asks.
4. Open the web address, press Ctrl+Shift+R, sign in and open one project.

An update does not change the service or nginx files. If a version brings new ones it says so: ask Lilly.
A changed `scripts/deploy.env` is not read by an update either; the server's copy is `/etc/vb/deploy.conf`.

**If it fails**

| It says | What it means | Do this |
|---|---|---|
| "Nothing live was changed" | the running version never stopped | send Lilly the lines above it |
| "the version from before is running again" | it failed, the version from before still fits the database, and it went back by itself | the same; the users can go on |
| "THE APP IS STOPPED" | the database has changed, or the version from before does not start either | send Lilly the lines. Either the cause is corrected and `./scripts/deploy.sh` is run again, or go back |

**Going back** to the version before: `./scripts/deploy.sh --rollback <commit>`. The update prints the exact line at its
end, also when it fails. The five newest versions, and the five newest backups, stay on the server; a failed update deletes neither.

- **No database change in between:** that one command is all. Nothing typed since is lost.
- **A database change in between:** it refuses, "This version does not fit the database". A backup must be restored
  first, and **everything typed since that backup is lost,** so correcting the new version is usually better. If it has to
  be done:
  1. On the server: `sudo systemctl disable --now vb-api vb-backup-db.timer vb-purge-imports.timer vb-write-archives.timer vb-weekly-check.timer`
     (`disable`, so that a restart of the machine does not start the app in the middle)
  2. Restore the backup the update named (`/var/backups/vb/…`) with the two commands at the top of
     `deploy/db_restore.sql`. The present database is kept under another name.
  3. Compare the user list with what it should be (section 7, step 4).
  4. `./scripts/deploy.sh --rollback <commit>`. It starts the app and the jobs again. If the app stops with "This database
     was restored to before a removal", do section 7, steps 5 to 7, and run this line once more.

**Once, on an installation from before the login split** (never on a server installed with these scripts):
`./venv/bin/python -m scripts.split_env` moves the owner login from `.env` to `.env.owner`. Both files then belong to
whoever ran it, mode 600: give `.env.owner` to the operator's account, and `.env` back to the web server's account (group
`vb`, mode 640). If the archive folders are already in use, give them and everything in them to the group `vb`: folders
mode 2770, files 440.

## 4. Scheduled jobs

The install sets them up. They run as the web server's account, the backup as the operator's.

| Job | When (server time) | What it does |
|---|---|---|
| `vb-backup-db` | daily, 02:30 | backs up the database, reads it back, then keeps the newest 14 |
| `vb-purge-imports` | daily, 03:10 | deletes uploaded import rows older than 90 days |
| `vb-write-archives` | daily, 03:30 | writes any baseline file still owed |
| `vb-weekly-check` | Mondays, 04:00 | checks the archive; the Removals page warns after 8 days without one |

`./scripts/deploy.sh --check` also asks the app itself for an answer. A job that needs a person ends as "failed". **Nobody is told by itself:** Ben looks once a week with
`./scripts/deploy.sh --check`, until IS connect the server's own alerting. The reason is in
`sudo journalctl -u <job> -n 50`; `sudo systemctl start <job>` runs it again.

`write_archives` prints how many files are still owed but does not fail on it: the weekly check reports them.

## 5. Backups

- **Every night the web server backs up the database** to `/var/backups/vb/nightly` (AR-33). The new backup is read back
  first; only then do those beyond the newest 14 go, so nights that fail never use up the good ones. A failed night shows
  as `vb-backup-db` "failed" in `./scripts/deploy.sh --check`. `sudo systemctl start vb-backup-db` makes one now.
- **IS back up both servers every day, whole (Azure Backup),** where Ben can change or delete nothing (AR-31). It is what
  is left when the web server is lost, and it covers the archive files. The backups on the web server do not replace it.
- **Open with IS before any client data goes in:** how long Azure Backup is kept, whether one database can be restored from
  it, and the key folder, which a whole-disk backup includes against the next rule.
- **Never back up the key folder** `/var/lib/vb/keys`. Exclude it from every backup, snapshot and sync, whole-machine
  snapshots included. Destroying a project's key is what makes a removed client's data unreadable; a copy of the key in a
  backup would undo that. The other side of the rule: if the key folder is lost, the archive files cannot be read again.
  The baselines themselves are still in the database.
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

1. Stop the web server, and pause the scheduled jobs:
   `sudo systemctl disable --now vb-api vb-backup-db.timer vb-purge-imports.timer vb-write-archives.timer vb-weekly-check.timer`
2. **Restore the database only. Never roll the archive file or key folder back with it.** They are what remembers the
   removals.
   Restore a full backup, never the data alone into a ready-made database: a data-only restore gives every audit record
   today's time. The two commands are at the top of `deploy/db_restore.sql`; the nightly backups are in
   `/var/backups/vb/nightly`.
3. If the backup is from an older version: `./venv/bin/alembic upgrade head`, and read what it prints.
4. **Compare the user list with what it should be.** A restore also brings back old passwords, people who had left, and
   admin rights that had been taken away. Nobody whose rights were taken away may act in step 6.
5. `./venv/bin/python -m scripts.repurge --check` says what there is to do and changes nothing. It also names the admins
   who can do it together. "Nothing to do": go to step 8.
6. **Only the counters are behind** (it says "the next … would be number …" and names no removed project): no admin is needed.
   `./venv/bin/python -m scripts.repurge --operator "<your name>"`, then step 7. This is the usual case after a restore: a
   project or baseline was made after the backup.
   **A removed project is back:** with two of those admins at the keyboard:
   `./venv/bin/python -m scripts.repurge --operator "<your name>" --requester-email <admin> --approver-email <admin>`
   - It moves the number counters forward, so no new project, baseline or removal request reuses an old number.
   - Each admin types their **own** password: the one in use at the restore point, if it has changed since.
   - Each project is shown again; type its `<client code>/<project code>`, promptly.
   - The database still requires two different, independent admins, the approver an admin for at least 30 days. Only the
     24-hour wait is skipped, because the removal was already approved once.
7. Run `--check` again. It must say "Nothing to do".
8. Correct what step 4 found. Start the web server and the scheduled jobs (step 1's command, with `enable`). Tell Ben,
   and the client contact of any project that was removed again.

If `--check` names a removed project that is back, and no pair of admins, the restore point is from before the admins were made or before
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

`sudo journalctl -u vb-api -n 50` shows the reason, a few lines above the end.

| It says | Do this |
|---|---|
| `MIGRATION_DATABASE_URL is in the web server's …` | run `scripts.split_env`, or take it out of the server's environment |
| `DATABASE_URL signs in with the database owner's rights` | point `DATABASE_URL` at `vb_app` |
| `The web server can read .env.owner` | give that file to the operator's account only, mode 600 |
| `VB_ARCHIVE_DIR is inside a code folder`, `must be two separate folders` | set them back to `/var/lib/vb/archive` and `/var/lib/vb/keys` in `/opt/vb/shared/.env` |
| `… are not set`, `is not a folder on this host`, `holds no folder for instance` | the archive folders are missing or not mounted; fix that, never create an empty one in their place |
| `holds none of the keys …: is the key folder mounted?` | mount it. If the keys are really lost, the old archive files can never be read again (the baselines are still in the database): call Ben, then give the installation a new identity (`scripts.stamp_instance <new id> --operator "<your name>" --restamp`, the same id in `VB_INSTANCE_ID`), so that new keys get new names. Removing a project from before that day then lists its old key as outstanding for good: the key is lost, not hidden |
| `The web server's account may not read …` | the group or mode of the archive folders: both group `vb`, mode 2770. The leading 2 and the group's write right tell the app that two accounts work here; without them each account locks the other out |
| `This database was restored to before a removal` | section 7 |
| `VB_INSTANCE_ID is … but this database is stamped …` | the wrong database, or a copy not yet given its own identity |

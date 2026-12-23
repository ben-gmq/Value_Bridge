-- Value Bridge: make room for a restored backup (docs/DEPLOY.md §3, Going back, and §7). By the database administrator,
-- with the app and its scheduled jobs stopped:
--     psql -h <database server> -U <administrator> -d postgres -f db_restore.sql
--     pg_restore -h <database server> -U <administrator> -d vb_prod_db --exit-on-error --single-transaction <backup file>
-- The present database is kept under another name; delete it only when the restored one has been checked. It holds
-- client data: do not keep it longer than a week.
\set ON_ERROR_STOP on
-- Another name or locale: add  -v dbname=...  or  -v locale=C.UTF-8  to the first command.
\if :{?dbname}
\else
  \set dbname vb_prod_db
\endif
\if :{?locale}
\else
  \set locale en_US.UTF-8
\endif
SELECT :'dbname' || '_before_' || to_char(now(), 'YYYYMMDD_HH24MI') AS kept \gset

ALTER DATABASE :"dbname" RENAME TO :"kept";
CREATE DATABASE :"dbname" OWNER vb_owner TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE :'locale' LC_CTYPE :'locale';
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO vb_app;
\echo Ready for pg_restore. The database from before is kept as :kept

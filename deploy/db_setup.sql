-- Value Bridge: the database, once, by the database administrator (Ben for now, AR-31). PostgreSQL 16 or newer.
--     sudo -u postgres psql -d postgres < db_setup.sql           on the database server; safe to run again
-- (with <, not -f: the account postgres may not open a file in your home folder)
-- It asks for a new password for each of the two logins (typed, not shown). The first install asks for both again: keep
-- them in a password manager, never in mail or chat. The names vb_owner and vb_app must stay exactly as they are.
-- Afterwards let the web server, and nothing else, connect as these two logins (pg_hba.conf, scram-sha-256).
\set ON_ERROR_STOP on
-- Another name or locale: add  -v dbname=...  or  -v locale=C.UTF-8  to the command above.
\if :{?dbname}
\else
  \set dbname vb_prod_db
\endif
\if :{?locale}
\else
  \set locale en_US.UTF-8
\endif

SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', name) FROM (VALUES ('vb_owner'), ('vb_app')) v(name)
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = name) \gexec
\echo Password for vb_owner:
\password vb_owner
\echo Password for vb_app:
\password vb_app

SELECT format('CREATE DATABASE %I OWNER vb_owner TEMPLATE template0 ENCODING ''UTF8'' LC_COLLATE %L LC_CTYPE %L',
              :'dbname', :'locale', :'locale')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'dbname') \gexec
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO vb_app;
\connect :"dbname"
ALTER SCHEMA public OWNER TO vb_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
\echo Done.

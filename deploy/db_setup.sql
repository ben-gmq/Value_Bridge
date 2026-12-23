-- Value Bridge: the database, once, by the database administrator (Fortience IS). PostgreSQL 16 or newer.
--     psql -h <database server> -U <administrator> -d postgres -f db_setup.sql
-- It asks for a new password for each of the two logins (typed, not shown). Give both to the server operator by the usual
-- secure way, not by mail or chat. The names vb_owner and vb_app must stay exactly as they are.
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

CREATE ROLE vb_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE vb_app   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\echo Password for vb_owner:
\password vb_owner
\echo Password for vb_app:
\password vb_app

CREATE DATABASE :"dbname" OWNER vb_owner TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE :'locale' LC_CTYPE :'locale';
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO vb_app;
\connect :"dbname"
ALTER SCHEMA public OWNER TO vb_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
\echo Done.

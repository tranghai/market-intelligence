-- Local login users for the group roles in roles_and_grants.sql.
-- Draft by Claude, 2026-12-17. Passwords come from .env through psql
-- variables; an empty password means that login is skipped.
-- For a shared or production server, create logins through your secret
-- manager instead of this file.

SELECT
  (:'app_pw'      <> '') AS make_app,
  (:'ingest_pw'   <> '') AS make_ingest,
  (:'reviewer_pw' <> '') AS make_reviewer,
  (:'readonly_pw' <> '') AS make_readonly
\gset

\if :make_app
  SELECT format('CREATE ROLE mi_app_login LOGIN PASSWORD %L IN ROLE mi_app', :'app_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_app_login') \gexec
  ALTER ROLE mi_app_login SET role = 'mi_app';
  \echo 'login mi_app_login ready (acts as mi_app)'
\endif

\if :make_ingest
  SELECT format('CREATE ROLE mi_ingest_login LOGIN PASSWORD %L IN ROLE mi_ingest', :'ingest_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_ingest_login') \gexec
  ALTER ROLE mi_ingest_login SET role = 'mi_ingest';
  \echo 'login mi_ingest_login ready (acts as mi_ingest)'
\endif

\if :make_reviewer
  SELECT format('CREATE ROLE mi_reviewer_login LOGIN PASSWORD %L IN ROLE mi_reviewer', :'reviewer_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_reviewer_login') \gexec
  ALTER ROLE mi_reviewer_login SET role = 'mi_reviewer';
  \echo 'login mi_reviewer_login ready (acts as mi_reviewer)'
\endif

\if :make_readonly
  SELECT format('CREATE ROLE mi_readonly_login LOGIN PASSWORD %L IN ROLE mi_readonly', :'readonly_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_readonly_login') \gexec
  ALTER ROLE mi_readonly_login SET role = 'mi_readonly';
  \echo 'login mi_readonly_login ready (acts as mi_readonly)'
\endif

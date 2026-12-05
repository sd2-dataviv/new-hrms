#!/bin/bash
# First start of a client's database: the app's own user hrms_app owns hr_manager (and its public schema); not a superuser.
set -euo pipefail
: "${APP_DB_PASSWORD:?}"
psql -v ON_ERROR_STOP=1 -v pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE hrms_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'pw';
ALTER DATABASE hr_manager OWNER TO hrms_app;
ALTER SCHEMA public OWNER TO hrms_app;
SQL

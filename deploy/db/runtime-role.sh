#!/usr/bin/env bash
# Once per database, where the app's owner login can't create logins (roadmap 66 phase 6): e.g. 5185 and the cloud
# client stacks, whose tables belong to hrms_app (not a superuser). Makes the runtime login hrms_runtime as the
# database superuser, inside the db container; the backend's start (python -m app.db_roles setup) then gives it its
# rights. Run on the computer with the stack, the password in RUNTIME_DB_PASSWORD (never on the command line):
#
#   read -rs RUNTIME_DB_PASSWORD; export RUNTIME_DB_PASSWORD
#   bash deploy/db/runtime-role.sh hrms-e2e-db-1          # the db container's name
#
# Then put the same value in the stack's .env (RUNTIME_DB_PASSWORD, or RUNTIME_DB_PASSWORD_5185 for 5185) and
# restart the backend. Safe to run again (it sets the password again).
set -euo pipefail
db="${1:?usage: runtime-role.sh <db container>}"
: "${RUNTIME_DB_PASSWORD:?set RUNTIME_DB_PASSWORD first (read -rs RUNTIME_DB_PASSWORD; export RUNTIME_DB_PASSWORD)}"
[ "${#RUNTIME_DB_PASSWORD}" -ge 12 ] || { echo "RUNTIME_DB_PASSWORD: 12 characters at least (openssl rand -hex 24)"; exit 2; }
user="${DB_SUPERUSER:-hr_user}"
dbname="${DB_NAME:-hr_manager}"
# the first line is the password (read inside the container, kept off psql's command line), the rest is the SQL
{
  printf '%s\n' "$RUNTIME_DB_PASSWORD"
  cat <<'SQL'
\getenv pw HRMS_RUNTIME_PW
SELECT format('CREATE ROLE hrms_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') \gexec
SELECT format('ALTER ROLE hrms_runtime WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
              :'pw') \gexec
SQL
} | MSYS_NO_PATHCONV=1 docker exec -i "$db" sh -c \
  'IFS= read -r HRMS_RUNTIME_PW; export HRMS_RUNTIME_PW; exec psql -v ON_ERROR_STOP=1 -U "$0" -d "$1" -q' \
  "$user" "$dbname"
echo "hrms_runtime is ready on $db: set the same password in the stack's .env and restart the backend"

#!/usr/bin/env bash
# Shared by backup.sh, restore-check.sh and restore-inside.sh (roadmap 31: encrypted, watched backups).
#   enc OUT            stdin -> OUT, encrypted with BACKUP_KEY (gpg, AES-256), when BACKUP_KEY is set
#   dec IN             IN -> stdout (decrypted when IN ends in .gpg)
#   status KEY JSON    the state in app_settings (the HRMS health page and alerts read it)
#   now_utc            2026-12-02T10:00:00Z

log() { echo "[${LOG_TAG:-backup} $(date '+%Y-%m-%d %H:%M:%S')] $*"; }
now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }

_gpg_home() {
  if [ -z "${GNUPGHOME:-}" ]; then
    GNUPGHOME="$(mktemp -d)"
    export GNUPGHOME
    chmod 700 "$GNUPGHOME"
  fi
}

enc() {
  _gpg_home
  gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 3 --symmetric --cipher-algo AES256 \
      --compress-algo none -o "$1" 3<<<"$BACKUP_KEY"
}

dec() {
  if [[ "$1" == *.gpg ]]; then
    [ -n "${BACKUP_KEY:-}" ] || { log "this backup is encrypted: set BACKUP_KEY (the key it was made with)"; return 3; }
    _gpg_home
    gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "$1" 3<<<"$BACKUP_KEY"
  else
    cat "$1"
  fi
}

status() {
  psql -q -v ON_ERROR_STOP=1 -v k="$1" -v v="$2" -d "${PGDATABASE}" >/dev/null 2>&1 <<'SQL' || log "could not record the status in the database"
insert into app_settings (key, value, updated_at) values (:'k', :'v', now() at time zone 'utc')
on conflict (key) do update set value = excluded.value, updated_at = excluded.updated_at;
SQL
}

# a reader that may stop early (pg_restore --list, tar): the rest of stdin is read, so gpg sees no broken pipe
drain() { "$@" && cat > /dev/null; }

# the file in a set: db.dump(.gpg) / documents.tar.gz(.gpg)
part() { if [ -f "$1/$2.gpg" ]; then echo "$1/$2.gpg"; else echo "$1/$2"; fi; }

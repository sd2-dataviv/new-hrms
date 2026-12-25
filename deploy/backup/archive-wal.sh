#!/usr/bin/env bash
# PostgreSQL's archive_command (roadmap 66 phase 6, point-in-time recovery), in the db container:
#
#   archive_command = 'bash /opt/hrms-backup/archive-wal.sh %p %f'
#
# One WAL file, compressed and (with BACKUP_KEY) encrypted, into WAL_DIR as NAME.gz(.gpg). Exit 0 only when the
# file is safely there: otherwise PostgreSQL keeps the WAL and tries again. A file already there (a retry after a
# crash) is left as it is.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="wal archive"
. "$here/lib.sh"

src="${1:?usage: archive-wal.sh %p %f}"
name="${2:?usage: archive-wal.sh %p %f}"
dir="${WAL_DIR:-/wal}"
[[ "$name" =~ ^([0-9A-F]{8}\.history|[0-9A-F]{24}(\.[0-9A-F]{8}\.backup|\.partial)?)$ ]] || { log "not a WAL file name: $name"; exit 1; }
[ -d "$dir" ] && [ -w "$dir" ] || { log "WAL_DIR ($dir) is missing or not writable"; exit 1; }
export GNUPGHOME="${TMPDIR:-/tmp}/hrms-gnupg-archive"
mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"

out="$dir/$name.gz"
[ -n "${BACKUP_KEY:-}" ] && out="$out.gpg"
[ -s "$out" ] && exit 0
tmp="$dir/.$name.partial-copy"
if [ -n "${BACKUP_KEY:-}" ]; then
  gzip -c "$src" | enc "$tmp"
else
  gzip -c "$src" > "$tmp"
fi
sync "$tmp" 2>/dev/null || true
mv -f "$tmp" "$out"

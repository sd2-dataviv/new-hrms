#!/usr/bin/env bash
# restore_command (roadmap 66 phase 6): one WAL file back from WAL_DIR, for a restore drill or a point-in-time
# restore. Exit 1 when the file is not there: for PostgreSQL that is the end of the archive.
#
#   restore_command = 'bash /opt/hrms-backup/restore-wal.sh %f %p'
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="wal restore"
. "$here/lib.sh"

name="${1:?usage: restore-wal.sh %f %p}"
dest="${2:?usage: restore-wal.sh %f %p}"
dir="${WAL_DIR:-/wal}"
export GNUPGHOME="${TMPDIR:-/tmp}/hrms-gnupg-restore"
mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"
for f in "$dir/$name.gz.gpg" "$dir/$name.gz"; do
  if [ -f "$f" ]; then
    dec "$f" | gunzip > "$dest.restoring"
    mv -f "$dest.restoring" "$dest"
    exit 0
  fi
done
exit 1

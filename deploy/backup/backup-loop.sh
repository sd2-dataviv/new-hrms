#!/usr/bin/env bash
# The `backup` container's main process: run backup.sh every day at BACKUP_TIME (HH:MM,
# container time zone TZ). No cron in the postgres image, so a sleep loop. A failed
# backup is logged (./deploy/hrms.sh logs backup) and retried the next night; the age
# of /backups/last-success shows whether backups are current. On start, a backup at once
# when the last good one is over 24 h old (the server was off at BACKUP_TIME).
# Roadmap 66 phase 6: after it, the weekly base backup for point-in-time recovery (basebackup.sh, when WAL
# archiving is on) and the monthly restore drill (pitr-drill.sh), each only when due.
set -uo pipefail

BACKUP_TIME="${BACKUP_TIME:-01:30}"
[[ "$BACKUP_TIME" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || { echo "[backup] BACKUP_TIME must be HH:MM, got '$BACKUP_TIME'"; exit 2; }
mkdir -p /backups
touch /backups/.write-test && rm -f /backups/.write-test || { echo "[backup] /backups (BACKUP_DIR) is not writable"; exit 2; }
echo "[backup] nightly at $BACKUP_TIME ($(date +%Z)), keeping ${BACKUP_KEEP_DAYS:-30} days, into BACKUP_DIR"

nightly() {
  bash /opt/hrms-backup/backup.sh || echo "[backup] the backup FAILED; it runs again at $BACKUP_TIME (or by hand: backup.sh)"
  bash /opt/hrms-backup/basebackup.sh --if-due || echo "[backup] the base backup FAILED; it is tried again tomorrow"
  bash /opt/hrms-backup/pitr-drill.sh --if-due || echo "[backup] the restore drill FAILED; see above"
}

trap 'exit 0' TERM INT
# catch up: the server (or PC) was off at BACKUP_TIME, or this is the first start
last=$(date -d "$(cat /backups/last-success 2>/dev/null || echo 1970-01-01)" +%s 2>/dev/null || echo 0)
if [ $(( $(date +%s) - last )) -gt 86400 ]; then
  echo "[backup] no backup in the last 24 h: one now"
  for _ in $(seq 1 60); do pg_isready -q && break; sleep 2; done
  nightly
fi
while true; do
  now=$(date +%s)
  next=$(date -d "today $BACKUP_TIME" +%s)
  [ "$next" -le "$now" ] && next=$(date -d "tomorrow $BACKUP_TIME" +%s)
  echo "[backup] next run $(date -d "@$next" '+%Y-%m-%d %H:%M %Z')"
  sleep $(( next - now )) &
  wait $!
  nightly
done

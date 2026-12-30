# HRMS runbook (for the client's IT)

The HRMS runs on one Linux server with Docker. Everything below is run on that server, in the
HRMS folder (the one with `docker-compose.prod.yml`). `./deploy/hrms.sh` is `docker compose`
with the right settings file (`backend/.env`) and project name (`hrms-prod`); anything after it
goes to docker compose.

## 1. What runs, and the ports

| Container | What it does | Port on the server |
|---|---|---|
| `frontend` | nginx: the web app; forwards `/api`, `/mcp`, `/iclock` to the backend; HTTPS | **80 and 443: the only open ports** |
| `backend` | the API (2 worker processes by default, `WEB_CONCURRENCY`) | none |
| `scheduler` | the background jobs: reminders, payroll auto-run, retention, device checks | none |
| `db` | PostgreSQL 16 | none |
| `backup` | the nightly backup | none |

The database and the API are reachable only inside Docker. Browsers, phones, the desktop
agent (`https://<domain>/api`) and the biometric machines (`/iclock`) all use ports 80/443.

## 2. Server

- **Recommended for up to ~5,000 employees: 4 vCPU, 8 GB RAM, 100 GB SSD**, Ubuntu 22.04/24.04 or
  similar, Docker Engine 24+ with the compose plugin 2.20+, and a second disk or NAS for backups.
- What was measured (Stage 2 load test, a test machine with 7.6 GB RAM for Docker and one API
  process): 5,004 employees, 6 months of attendance (702k days, 1.5M punches). Main pages 0.1–1.4 s;
  one month's payroll for 4,920 people 5.5 min; 300 camera check-ins in a minute with no errors.
  One API process kept about one CPU core busy; the recommendation above leaves room for two API
  workers, the database and the jobs. It is a sizing estimate, not a measured minimum.
- Outbound access the server needs: the SMTP server, the face model's address, the Ollama server.

## 3. First install

1. Copy the HRMS folder to the server (e.g. `/opt/hrms`), then `chmod +x deploy/*.sh deploy/backup/*.sh`.
2. `cp backend/.env.production.example backend/.env && chmod 600 backend/.env`, and fill in every
   `<...>`. Generate the secrets with `openssl rand -hex 32` (SECRET_KEY, ATTENDANCE_WEBHOOK_SECRET)
   and `openssl rand -hex 24` (POSTGRES_PASSWORD). Keep a copy of this file in the company's
   password safe: without SECRET_KEY a backup's stored secrets and MFA set-ups can't be read.
3. Create the backup folder (`BACKUP_DIR`, e.g. the NAS mount `/mnt/hrms-backups`).
4. Set up HTTPS (section 4), then: `./deploy/hrms.sh up -d --build`
5. `./deploy/hrms.sh ps`: after 2–3 minutes `backend` and `scheduler` show `(healthy)`.
   `curl -s https://<domain>/api/health` answers `"status": "ok"` (or `degraded`, with the reason).

The settings are checked at start (`APP_ENV=production`): the backend refuses to start with demo
data, open sign-up, a default or short database password, a CORS rule that lets any site in, or
a SECRET_KEY under 32 characters. `./deploy/hrms.sh logs backend` says which.

## 4. Domain and HTTPS (choose one)

Point the domain's DNS (e.g. `hrms.client-company.com`) at the server first.

**A. This server does HTTPS (`TLS_MODE=files`)**: nginx uses certificate files on the host.
- The company's own certificate: put the full chain and the key on the server (key `chmod 600`)
  and set `TLS_CERT_PATH` / `TLS_KEY_PATH` in `backend/.env`.
- Or a free Let's Encrypt certificate with certbot on the host (`apt install certbot`). The first
  time, before starting the stack (port 80 must be free):
  `certbot certonly --standalone -d hrms.client-company.com`
  then `TLS_CERT_PATH=/etc/letsencrypt/live/hrms.client-company.com/fullchain.pem` and
  `TLS_KEY_PATH=/etc/letsencrypt/live/hrms.client-company.com/privkey.pem`.
  Renewal (certbot's timer runs it twice a day; the app is down for a few seconds when it renews):
  `certbot renew --pre-hook "/opt/hrms/deploy/hrms.sh stop frontend" --post-hook "/opt/hrms/deploy/hrms.sh start frontend"`
  (put the two hooks in `/etc/letsencrypt/renewal/<domain>.conf` as `pre_hook` / `post_hook`).
- Port 80 sends everyone to HTTPS, except `/iclock` (biometric machines often can't do HTTPS).
  HSTS is on (`HSTS_MAX_AGE`, 1 year): browsers then refuse plain HTTP for this domain.
- `TRUSTED_PROXY_HOPS=1`.

**B. The company's own reverse proxy / load balancer does HTTPS (`TLS_MODE=proxy`)**: it
forwards plain HTTP to this server's port 80 (with `X-Forwarded-For` and `X-Forwarded-Proto`).
Set `TRUSTED_PROXY_HOPS=2` and `REAL_IP_FROM=<the proxy's IP>`. Let only the proxy reach port 80
(firewall). HSTS is sent unless `HSTS_MAX_AGE=0` (or set it on the proxy instead). Port 443 is unused.

After changing any of these: `./deploy/hrms.sh up -d`.

## 5. First HR account, MFA, more HR users

- The first start of an empty database creates one HR Head from `INITIAL_ADMIN_EMAIL` /
  `INITIAL_ADMIN_PASSWORD` (nothing else, as `DEMO_MODE=false`). Sign in, change the password
  (Change password, in the sidebar), and set up the authenticator app (MFA) when asked; keep the 10 recovery codes safe.
  MFA is required for every HR account (after 7 days' grace; HR can change this on *Sign-in security*).
- More HR users: the HR Head opens *Employees → Create user*, role HR, and picks the HR access
  (full HR or a limited HR role). Each sets up MFA at their first sign-in.
- Then remove `INITIAL_ADMIN_PASSWORD` from `backend/.env` (it is only used on an empty database).

### 5 b. The system root (super user) and the companies' Admins (roadmap 20)

- Set `SYSTEM_ROOT_EMAIL` (and `SYSTEM_ROOT_NAME`) in `backend/.env` before the first start. The root
  is created with **no password**: a "set your password" link is emailed (needs `SMTP_*` and
  `PUBLIC_APP_URL`). Without email, print a link on the server:
  `./deploy/hrms.sh exec backend python seed.py --root-link`.
- The root signs in at `https://<domain>/system/login` (password + a code by email, or the
  authenticator app set up on *My account*), then creates the companies, their factories and their
  Admins. Each Admin gets the same kind of link. `SYSTEM_ALLOW_IPS` can limit `/system` to the
  office network.
- Keep two roots (the console refuses to turn off the last one).

## 6. Every day: status, health, logs

- Status: `./deploy/hrms.sh ps` (all `Up`, backend and scheduler `(healthy)`).
- Health: `https://<domain>/api/health` (public: ok / degraded / down, 503 when the database is
  down). HR sees the details (jobs, errors, disk, face model) in the app.
- Alerts: failed background jobs, server errors (500s) and a disk under 10 % free are sent in-app
  to HR and by e-mail to `IT_ALERT_EMAIL`.
- Logs: `./deploy/hrms.sh logs -f --tail 200 backend` (or `scheduler`, `frontend`, `db`, `backup`).
  Docker keeps 5 × 20 MB per container, rotated automatically.
- Restarts: containers restart on their own after a crash or a server reboot (`restart: unless-stopped`).

## 7. Update to a new version

1. Take a backup now: `./deploy/hrms.sh exec backup bash /opt/hrms-backup/backup.sh`
2. Note the running version (`HRMS_VERSION` in `backend/.env`). Replace the HRMS folder's files
   with the new version, **keeping `backend/.env`**. Set the new `HRMS_VERSION`.
3. `./deploy/hrms.sh up -d --build`. The new images get the new version tag; the old ones stay.
4. What happens: the backend starts with `alembic upgrade head` (the database changes for the new
   version, automatic), then `seed.py` (does nothing on an existing database), then the API. The
   scheduler waits until the backend is healthy. Watch `./deploy/hrms.sh logs -f backend`; on a big
   database the first start after an update can take a few minutes.
5. Check: `ps` healthy, sign in, open a few pages.

## 8. Backups

- Every night at `BACKUP_TIME` (01:30) the `backup` container writes a folder
  `hrms-YYYYmmdd-HHMMSS` into `BACKUP_DIR`: `db.dump` (the database), `documents.tar.gz` (all
  generated and uploaded documents), `SHA256SUMS`, `info.txt` (row counts). 30 days are kept
  (`BACKUP_KEEP_DAYS`). `BACKUP_DIR/last-success` shows the last good one.
- Off the server: mount the NAS or another disk at `BACKUP_DIR`, or set `BACKUP_COPY_CMD` (runs in
  the backup container after each backup, `$BACKUP_SET` = the new folder; e.g. add a second mount
  `/backups-offsite` in docker-compose.prod.yml and use `'cp -r "$BACKUP_SET" /backups-offsite/'`),
  or copy `BACKUP_DIR` with the company's own backup tool.
- **Encrypted (roadmap 31):** with `BACKUP_KEY` set in the `.env`, the two files are `db.dump.gpg` and
  `documents.tar.gz.gpg` (gpg AES-256). Generate the key once (`openssl rand -base64 33`) and keep a copy
  in the password safe, **apart from the server and the backup disk**. Without it no backup can be restored, and
  a new key does not open the old backups. Without `BACKUP_KEY` the backups are plain, and System health and the
  weekly alert say so.
- **Watched:** every run writes its result to the database. Integrations → System health → Backups shows
  the last good backup, the last run and the last test restore. Full HR (and `IT_ALERT_EMAIL`) get an alert once
  a day while the last run failed or no backup finished for 26 h.
- **Test restore, automatic:** every `RESTORE_CHECK_DAYS` (30) days the new set is restored into a scratch
  database `hrms_restore_check` (dropped afterwards). It checks the checksums, that the database restores, and
  that tables, migration, employees and document files match the backup. The result is on System health, with an
  alert when it fails. By hand: `./deploy/hrms.sh exec backup bash /opt/hrms-backup/restore-check.sh /backups/<set>`.
  This does not replace the quarterly full restore test (section 9), which also starts the app.
- On start, the backup container makes a backup at once if the last good one is over 24 h old (the server
  was off at `BACKUP_TIME`).
- A backup by hand: `./deploy/hrms.sh exec backup bash /opt/hrms-backup/backup.sh`
- Check them: `./deploy/hrms.sh logs backup`, and `cat $BACKUP_DIR/hrms-*/info.txt | tail`.

### 8a. Point-in-time recovery (roadmap §66 phase 6)

- **WAL archive:** the database archives every WAL file into `BACKUP_DIR/wal` (`deploy/backup/archive-wal.sh`,
  compressed and encrypted with `BACKUP_KEY`). A file is closed at most 5 minutes after anything was written
  (`archive_timeout=300`); an idle database writes none. If archiving fails, PostgreSQL keeps the WAL and tries again.
- **Base backup, weekly:** after the nightly backup the backup container makes one when the last is
  `BASE_BACKUP_DAYS` (7) old (`basebackup.sh`, into `BACKUP_DIR/base/`), keeps `BASE_BACKUP_KEEP` (2) and removes
  the WAL older than the oldest one kept: a restore can go to any time of about the last 14 days.
  By hand: `./deploy/hrms.sh exec backup bash /opt/hrms-backup/basebackup.sh`
- **Restore drill, monthly:** every `PITR_DRILL_DAYS` (30) days `pitr-drill.sh` restores the newest base backup and
  the WAL into a scratch server inside the backup container, to 10 minutes ago, checks the audit rows against the
  live database and records the time it took. By hand:
  `./deploy/hrms.sh exec backup bash /opt/hrms-backup/pitr-drill.sh` (or with a time: `"2026-12-25 10:20:00"`, UTC).
  It prints a row for the drill table below; paste it there.
- **Watched:** System health → Point-in-Time Recovery (the last WAL archived, the base backup, the drill) and two
  Security Controls checks. `BACKUP_DIR/wal` must be on the backup disk, and copied off the server with the rest.
- **The documents** are not in the WAL: a point-in-time restore brings back the database only (section 9).

## 9. Restore, and the test restore

`./deploy/backup/restore.sh hrms-20261117-013000` (a folder name in `BACKUP_DIR`) asks you to type
`RESTORE`, stops the app, **replaces the whole database and all documents** with the backup's, and
starts the app again (`--no-start` leaves it stopped, to look first). An encrypted set needs the same `BACKUP_KEY` in the `.env`. On a new server: install as
in section 3 (same `backend/.env`, above all the same SECRET_KEY), copy the backup folder into
`BACKUP_DIR`, run restore.sh (no `up` before it is needed).

**Test the backups every 3 months** on a spare machine or a second project on the same server:
use a copy of `backend/.env` with other ports (`HTTP_PORT`, `HTTPS_PORT`) and `BACKUP_DIR`, then
`HRMS_ENV_FILE=/path/copy.env HRMS_PROJECT=hrms-restore ./deploy/backup/restore.sh <set> --yes`,
sign in, check a few people and documents, and remove it with
`HRMS_ENV_FILE=... HRMS_PROJECT=hrms-restore ./deploy/hrms.sh --profile tools down -v`.
(Tested 2026-11-17: backup 7 s, restore into an empty stack 24 s, every table's row count and
every document file identical.)

### 9a. Point-in-time restore

`./deploy/backup/restore-pitr.sh "2026-12-25 10:20:00"` (UTC) asks you to type `RESTORE`, stops the app and the
database, keeps the current database files in `BACKUP_DIR` as `before-pitr-*.tar.gz.gpg`, puts the newest base
backup before that time in their place, starts the database (it replays the WAL to the time and opens on a new
timeline), clears the recovery settings and starts the app. The time it takes is the RTO of that restore.
Use it to undo a mistake of the last two weeks (a wrong import, a deleted company); for an older point, restore a
nightly set (section 9). Tested 2026-12-25 on a throwaway copy of this stack: the rows written after the time were
gone, the ones before it were there.

### 9b. Recovery targets

| Target | Value | How it is met | Not covered |
|---|---|---|---|
| RPO (work that can be lost) | 15 minutes | WAL closed every 5 minutes while anything is written, archived at once; base backup weekly | a server whose disk and `BACKUP_DIR` are lost together (keep the WAL off the server) |
| RTO (time to be back) | 4 hours | restore-pitr.sh; the time grows with the database and the WAL to replay: each drill (below) measures it on this stack | a new server: install it first (section 3), then restore |
| Availability | one server, not 99.9 % | restarts by itself, health checks, alerts | a standby server and failover (out of scope until 99.9 % is a firm requirement) |

Drills (paste the row pitr-drill.sh prints):

| Date | Stack | Restored to | Took | Result |
|---|---|---|---|---|
| 2026-12-25 | throwaway copy of docker-compose.prod.yml (db + backup) | 2026-12-25 07:56:59 UTC | 1 min (14 s) | OK (12 audit rows match) |

## 10. Rollback (an update went wrong)

1. `./deploy/hrms.sh down` (keeps the data).
2. Set `HRMS_VERSION` back to the previous version and put back that version's files.
3. The new version may have changed the database: restore this morning's (or the pre-update)
   backup: `./deploy/backup/restore.sh <set made before the update>`. It starts the old version on it.
   Anything entered since that backup is lost: tell HR.
4. Without a database change (the release notes say so) step 3 is not needed: `./deploy/hrms.sh up -d`.

## 11. Rotate secrets

Edit `backend/.env`, then `./deploy/hrms.sh up -d` (recreates the containers that use it).
- **SECRET_KEY** (only if it leaked): everyone is signed out, the desktop agents sign in again by
  themselves. Everything stored encrypted becomes unreadable and must be re-entered: camera
  addresses, face-server keys, webhook secrets, SSO client secrets, WhatsApp/Twilio tokens. All
  MFA set-ups and recovery codes stop working too; after the change, reset MFA for everyone (they
  set it up again at the next sign-in):
  `./deploy/hrms.sh exec db psql -U hr_user -d hr_manager -c "UPDATE account_security SET mfa_secret=NULL, mfa_enabled_at=NULL, mfa_pending_secret=NULL, mfa_pending_at=NULL, mfa_last_step=NULL; DELETE FROM mfa_recovery_codes; DELETE FROM trusted_devices;"`
- **POSTGRES_PASSWORD**: change it in the database first, then in the file:
  `./deploy/hrms.sh exec db psql -U hr_user -d hr_manager -c "ALTER USER hr_user PASSWORD '<new>'"`,
  edit `backend/.env`, `./deploy/hrms.sh up -d`.
- **ATTENDANCE_WEBHOOK_SECRET / FACE_MODEL_API_KEY**: change it on the face model too, at the same time.
- **SMTP password, OLLAMA_API_KEY**: just change and `up -d`.

### 11a. The app's own database login and the audit log (roadmap §66 phase 6)

- With `RUNTIME_DB_PASSWORD` in `backend/.env` (a random value: `openssl rand -hex 24`), the backend and the
  scheduler run as `hrms_runtime`: it owns nothing and can add and read audit rows but not change or delete them
  (the database refuses). `hr_user` stays the owner and runs the migrations. The backend's start makes the login and
  its rights (`python -m app.db_roles setup`). System health → Audit log says which login the app uses; so does
  `docker exec <backend container> python -m app.db_roles status` ("the app's login").
- A stack whose owner login can't make logins (the client stacks: `hrms_app`): once, on that
  computer, `read -rs RUNTIME_DB_PASSWORD; export RUNTIME_DB_PASSWORD; bash deploy/db/runtime-role.sh <db container>`,
  then the same value in the stack's `.env` (`RUNTIME_DB_PASSWORD`) and restart the backend.
- Audit rows older than the retention years (7 at least) are removed only through the database's
  `hrms_audit_trim()`. A trigger stops a change by mistake even for the owner. Every night the day's audit seal is
  e-mailed to `IT_ALERT_EMAIL` (keep those e-mails: they prove the rows were not changed later).
- What it does not cover: someone who can run commands on the server or in the backend container can read the
  owner's password from `backend/.env`; the nightly seal chain (Security Controls → Verify) shows such a change.

## 12. Devices and connected services

- **Biometric machines (ZKTeco / eSSL, ADMS)**: set the machine's server to `<domain>` port 80
  (or 443 if it supports HTTPS); it pushes to `/iclock`. Set `ICLOCK_ALLOW` to the factory
  networks (e.g. `10.20.0.0/16,192.168.1.0/24`): others get 403. `all` (the default) lets anyone
  who knows a machine's serial number push punches. In proxy mode set `REAL_IP_FROM` too.
- **Face model (cameras)**: Group HR adds it in the app, on *Devices → Face Models* (its address as this server
  reaches it, and its API key); one model is the **default** (*Make Default*), the others serve the sites ticked on
  them. Changes apply without a restart (the live link re-reads the list every 15 s). `FACE_MODEL_URL` /
  `FACE_MODEL_API_KEY` in `backend/.env` are read once, on the first start, to make the first default row; after
  that only the list counts. Unknown faces and how long face photos stay are set on *Face Attendance*. A model
  that posts the older way calls `https://<domain>/api/attendance/detected` with its model's webhook secret.
- **Ollama (AI features)**: `OLLAMA_URL` (+ `OLLAMA_API_KEY`); empty = AI off. HR picks the model
  on *AI settings*.
- **Desktop agent (employees' PCs)**: in its `.env`, `API_URL=https://<domain>/api` (not port
  8020; see `backend/desktop_agent/.env.example`).
- **E-mail**: `SMTP_*`; `HR_ALERT_EMAIL` (HR's daily alerts) and `IT_ALERT_EMAIL` (IT alerts).

## 13. Before go-live: the settings to decide (roadmap 22)

| Setting | What to set | Why |
|---|---|---|
| Ports | only 80 / 443 published (the stack does this) | the database, backend and Redis stay inside |
| `ICLOCK_ALLOW` | the factory networks of the biometric machines | `all` lets anyone with a serial number push punches |
| `FRAME_ANCESTORS` | `'self'` (standalone) | the app can't be shown inside another site (clickjacking); only if it must open inside WorkflowHub, that address, decided with the WorkflowHub gate |
| `RATE_LIMIT_STORAGE_URI` | `redis://redis:6379/0` (the default in `docker-compose.prod.yml`) | sign-in limits shared by all workers |
| `PUBLIC_APP_URL` | `https://<domain>` | links in emails (invitations, offers); the SAML addresses given to the identity provider |
| `RUNTIME_DB_PASSWORD` | a random value (`openssl rand -hex 24`) | the app's login can't change the audit log (section 11a) |
| `BACKUP_DIR` / `BACKUP_KEY` | a second disk or NAS / a key kept apart | nightly sets, the WAL archive and base backups (section 8a) |
| `SMTP_*` | a working mailbox | invitations, codes, alerts; the root's sign-in code |
| `SYSTEM_ROOT_EMAIL` | the root's email | the first root |
| Messaging | Twilio / Meta keys entered on *Messaging*; DLT for India SMS; approved WhatsApp templates | real WhatsApp and SMS |

### 13a. The client's SOP settings (roadmap §82)

After an update that brings §82, set the Supreme Ventures SOP values (hiring, probation, onboarding steps, exit
interview form, retirement ages, yearly disclosures) in one step. A dry run first; nothing is saved without `--apply`:

    ./deploy/hrms.sh exec backend python scripts/sop_settings.py
    ./deploy/hrms.sh exec backend python scripts/sop_settings.py --apply --by <full-HR person's email>

Add `--entity <id or name>` when there is not exactly one Jamaican company. Each area is in the audit log under the
`--by` person; running it again changes nothing. What is set: `docs/plans/2026-12-29-p16-sop-settings.md`.

### 13b. A Jamaican company that starts payroll mid-year (roadmap §83)

Import each month the old payroll paid this calendar year (Bulk Import → *Year So Far (Jamaica)*): gross and both
sides of NIS, NHT, Education Tax and the pension, PAYE and HEART, as on the old payslips. The P45, the P24s, the S02
and the pension notice then count them; the S01 of those months stays empty (the old system filed them).

## 14. Live video from a site gateway

HR's live camera views pass through the HRMS by default (*Through the HRMS*). To keep video out of the HRMS, run a
WebRTC gateway at the site and switch *Devices → Face Models → Live Video* to *From the Site Gateway* (Group HR).
The HRMS then only checks who may watch, records the view (once per person, camera and 10 minutes) and passes the
connection text; the video goes from the gateway straight to the browser. *Off* means no live video (one picture
can still be taken, e.g. to register a face).

1. Install MediaMTX on the face box (or another machine at the site that reaches the cameras), starting from
   `deploy/mediamtx/mediamtx.yml.example`: one path per camera (its H.264 sub-stream) and a user `hrms` with read
   rights only.
2. Network: the HRMS server reaches the gateway's WHEP port (TCP 8889); the viewers' browsers reach its media port
   (UDP 8189) directly, on the site network or a VPN. For viewers outside, put the machine's public address in
   `webrtcAdditionalHosts` or add a TURN server. The page's content policy does not change: the browser never calls
   the gateway's web address.
3. *Devices → Face Models*, on each face model: *Gateway Address* (e.g. `http://192.168.1.10:8889`, as the HRMS
   server reaches it) and *Gateway Sign-in* (`hrms:<password>`, or a token for a gateway that takes a Bearer token).
   The sign-in is kept encrypted and never shown again; a new address drops it.
4. *Devices → Cameras → Edit → Stream Name*: the camera's path on the gateway (e.g. `gate-1`).
5. Pick *From the Site Gateway* under *Live Video*, then open *Live Picture* on a camera to check.

What HR may see: "refused the HRMS's sign-in" (the user, password or read right), "no stream called …" (the path, or
the camera is off), "didn't answer in time" (the gateway is down, or the camera takes longer than 8 s to start), "No
video arrived" (the browser can't reach the media port). Back to the old way: pick *Through the HRMS*.

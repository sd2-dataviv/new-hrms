# Encryption and key management

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<IT administrator>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. What is encrypted

| Data | How | Key | Where in the code |
|---|---|---|---|
| Stored files (documents, letters, uploads, photos, payslips) | AES-256-GCM per file; a changed byte is refused | `FILES_KEY` (32 bytes, base64); old keys in `FILES_KEY_OLD` still read | `services/filestore.py` |
| Sensitive columns: bank account numbers, IBANs, ID numbers, pre-boarding answers | AES-256-SIV (searchable) / AES-256-GCM | derived from the file key, separately per use | `core/fieldcrypt.py` |
| Small secrets: camera addresses, face-server / webhook secrets, SSO client secrets, two-step secrets, messaging tokens, the company seal's private key, push keys | Fernet (AES-128-CBC + HMAC) | derived from `SECRET_KEY` | `services/secretbox.py` |
| Passwords | bcrypt hash (never stored plain) | none | `core/security.py` |
| Refresh tokens, API keys, recovery codes, set-password links | SHA-256 hash | none | `models/refresh_token.py`, `models/integrations.py` |
| Sign-in tokens | HS256 JWT, 30 minutes | `SECRET_KEY` | `core/security.py` |
| Backups (database dump, documents) | gpg AES-256, streamed, no plain copy on disk | `BACKUP_KEY` | `deploy/backup/` |
| Webhooks to the company's systems | HMAC-SHA256 signature on every call | a secret per webhook | `services/webhooks.py` |
| Signed letters and agreements | PAdES digital seal (self-made, or the company's uploaded DSC) | the seal's key, sealed in the database | `services/pdf_seal.py` |
| Traffic | TLS (HTTPS) at nginx (`TLS_MODE=files`) or at the company's proxy (`TLS_MODE=proxy`); HSTS 1 year | the TLS certificate | `frontend/docker/05-hrms-mode.sh` |

Not done by the HRMS: encryption of the database files and the server disk. `[Company]` Use full-disk encryption
(e.g. LUKS) on the server and the backup disk, or the hosting provider's encrypted volumes.

The evidence pack's `encryption.json` shows, without the keys: whether `FILES_KEY` is set, how many old keys are
still read, whether `SECRET_KEY` is strong enough, and whether backups are encrypted.

## 2. The keys

| Key | Made with | Kept | If it is lost | If it leaks |
|---|---|---|---|---|
| `SECRET_KEY` (32+ chars; the app refuses a weak one in production) | `openssl rand -hex 32` | `backend/.env` (chmod 600) + the company password safe | stored secrets and two-step set-ups can't be read: re-enter them, reset two-step | rotate (RUNBOOK §11): everyone signed out, re-enter secrets, reset two-step |
| `FILES_KEY` | `python -c "from app.services.filestore import new_key; print(new_key())"` | `.env` + password safe, **apart from the server** | stored files and sealed columns can't be read | set a new `FILES_KEY`, move the old one to `FILES_KEY_OLD`, re-encrypt (`encrypt_existing`) |
| `BACKUP_KEY` (16+ chars; the example text is refused) | `openssl rand -base64 33` | password safe, **apart from the server and the backup disk** | no backup can be restored | new key for new backups; old backups stay readable only with the old key: keep both until they expire |
| `POSTGRES_PASSWORD` (12+ chars in production) | `openssl rand -hex 24` | `.env` + password safe | reset in the database | change in the database, then `.env` (RUNBOOK §11) |
| TLS private key | the certificate provider / certbot | the server (chmod 600) | renew | revoke and re-issue |
| `ATTENDANCE_WEBHOOK_SECRET`, `FACE_MODEL_API_KEY` | `openssl rand -hex 32` | `.env`, face model | cameras stop posting | change on both sides at once |

## 3. Rules

- `[Company]` Keys are made on the server or a trusted PC, never sent by e-mail or chat, and stored in the company
  password safe with two named people who can open it.
- `[Company]` Rotate `SECRET_KEY` and `FILES_KEY` only on suspicion of a leak, or `<every N years>`; rotate API keys
  and webhook secrets when the person who set them up leaves.
- `[Company]` Record each rotation (date, who, why) in `<the change log>`.
- `[HRMS]` Keys are never shown in the app, the logs or the evidence pack; tokens in URLs are masked in the server
  logs (`core/log_redact.py`).

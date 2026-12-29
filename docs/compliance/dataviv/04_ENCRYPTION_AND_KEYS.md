# Encryption and key management (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Operations lead>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

The product's own encryption (files AES-256-GCM, sealed columns, hashed tokens, encrypted backups) is described in
the customer kit, `../04_ENCRYPTION_AND_KEYS.md`. This document covers Dataviv's own systems and keys.

## 1. What is encrypted

| Data | How | Who sets it up |
|---|---|---|
| Laptops | full-disk encryption (BitLocker / FileVault / LUKS), enforced and reported by MDM | Operations lead |
| Phones with work e-mail or MFA apps | device encryption and screen lock, enforced by MDM or the e-mail app's policy | Operations lead |
| Servers (the client's server, cloud stacks, control plane) | provider's encrypted volumes or LUKS; HRMS files and backups also encrypted by the product | Operations lead |
| Traffic | HTTPS (TLS 1.2+) for every site and API; SSH for servers; git over SSH / HTTPS | Operations lead |
| Backups | gpg AES-256 by the backup service (`BACKUP_KEY` of the client's server and per-client keys); off-site copies stay encrypted | Operations lead |
| Cloud client secrets | sealed with `CP_MASTER_KEY` in the control plane | Operations lead |
| Support files from customers | an encrypted folder or encrypted archive; never plain e-mail attachments where avoidable | Support lead |
| Password manager vaults | the manager's own end-to-end encryption | Security owner |

## 2. Keys and secrets

| Key / secret | Kept | Who can open | If it leaks |
|---|---|---|---|
| Android release signing key (upload key) | password manager + offline encrypted copy; Play App Signing holds the app signing key | Director, Engineering lead | ask Google to reset the upload key; tell users if a bad build went out |
| Image signing key (if images are signed, e.g. cosign) | CI secret store + password manager | Engineering lead | revoke, re-sign, publish new digests |
| `CP_MASTER_KEY` (control plane) | server `.env` (chmod 600) + password manager, apart from backups | Operations lead + deputy | rotate, re-seal client secrets |
| The client's server `.env` (`SECRET_KEY`, `FILES_KEY`, DB password) | server `.env` + password manager | Operations lead + deputy | rotate (RUNBOOK §11) |
| Backup keys (`BACKUP_KEY` of the client's server, per-client) | password manager, apart from the server and backup disk; never printed | Operations lead + deputy | new key for new backups; keep the old one until old sets expire |
| Push relay key, relay HMAC keys per client | server `.env` + password manager | Operations lead | rotate, update clients |
| CI tokens, registry tokens, cloud API tokens | CI secret store; expiry `<90 days>` | Engineering / Operations lead | revoke at once, check what they did |
| SSH keys | each person's laptop (passphrase), public halves on servers | the person | remove from servers, issue new |
| TLS certificates | the server or the proxy (`<Cloudflare>`) | Operations lead | revoke and re-issue |
| Third-party API keys (SMTP, WhatsApp, SMS, Razorpay test / live) | `.env` or sealed in the app; password manager | Operations lead | rotate at the provider |

## 3. Rules

- Secrets are never committed. `.gitignore` keeps `.env` files out; `gitleaks` runs in `scripts/security_scan.sh`
  and `<in CI on every push>`. A committed secret is treated as leaked: rotate it, then clean history if needed.
- Secrets are never sent by e-mail or chat; share them through the password manager.
- Keys are made on a trusted machine (`openssl rand`, the product's `new_key()`), not online generators.
- Rotation: when someone who knew a key leaves, on suspicion of a leak, and `<CI / cloud tokens every 90 days>`.
  Record each rotation (date, key, who, why) in `<the change log>`.
- Cryptography choices follow current practice (AES-256, SHA-256, TLS 1.2+); the engineering lead reviews them
  when a library or standard changes.

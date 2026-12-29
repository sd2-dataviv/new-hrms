# Backup and restore (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Operations lead>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. What is backed up

| Data | How | How often | Kept | Off-site copy |
|---|---|---|---|---|
| Source code repo (all branches, tags) | the git host plus a mirror (`git clone --mirror`) to `<second location>` | daily mirror | all history | yes, encrypted, `<location>` |
| Release artefacts (images, APK / AAB, SBOMs, scan reports) | image registry + `<artefact store>`; scan reports in `docs/compliance/scans/` in git | each release | `<3 years>` | yes |
| The client's company (its own server) | the product's backup service (§31): nightly `db.dump` + `documents.tar.gz`, gpg AES-256 with that server's `BACKUP_KEY`, 30 days | nightly | 30 days | `<BACKUP_COPY_CMD to …>` |
| Cloud client stacks (when live) | the same backup service per client, own key; control plane backs up before each update | nightly + before updates | per contract, default 30 days | yes, `<location>` |
| Control plane database | `<pg_dump>` encrypted | nightly | 30 days | yes |
| Dataviv's HRMS instance | the product's backup service | nightly | 30 days | yes |
| Company documents, contracts, ISMS records | `<office suite>` with version history + `<export>` | continuous / monthly | per `11_...` | `<yes>` |
| Keys and `.env` files | password manager (not with the backups) | on change | current + previous | the manager's own replication |
| Laptops | not backed up as a whole: work lives in git and the office suite | — | — | — |

## 2. Targets

| Service | RPO (data that may be lost) | RTO (time to be back) |
|---|---|---|
| Source code | 1 day (any developer clone is also a copy) | 1 day to a new git host |
| The client's company | 24 hours | `<1 working day>` |
| Cloud client stacks | 24 hours `<or as agreed>` | `<4 hours>` on the same server, `<1 day>` on a new one |
| Release ability (build and ship a fix) | — | `<2 days>` without the git host or CI |

## 3. Checks

- `[Product]` Every 30 days the backup service restores the newest set into a scratch database and compares it;
  the result shows on System health and in the controls dashboard (`restore_check`, `backup_fresh`,
  `backup_encrypted`, `offsite_backup`).
- `[Dataviv]` **Quarterly full restore test** of the client's company or one cloud stack on a spare machine: restore, start,
  sign in, check people, documents and a payslip. Record date, set, who, time taken, result in Registers → Reviews
  (or `<the restore test log>`).
- `[Dataviv]` **Yearly repo restore test:** clone the mirror on a clean machine, build the images and run the unit
  tests. Record it.
- `[Dataviv]` Check backup alerts every working day; act on a failure the same day.

## 4. Rules

- Backup keys are kept apart from the backups (password manager, two named people).
- Off-site copies are in a different provider or region from the primary.
- At least one copy cannot be deleted by the same credentials that run the servers (an offline copy, or object
  storage with versioning and delete protection) so ransomware or a stolen admin token can't remove every copy.
- Customer data received in support is not backed up by Dataviv; it is deleted on schedule (`11_...`).

# Data retention and deletion (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` with `<Privacy contact>` |
| Approved by | `<Director>`, `<Legal>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>`, and when a law changes |

## 1. What Dataviv keeps and for how long

| Data | Kept for | Then | Basis |
|---|---|---|---|
| Source code and history | life of the product | — | product record |
| Release artefacts, SBOMs, scan reports | `<3 years>` after the release stops being supported | deleted | evidence, customer questions |
| ISMS records (policies, risk register, reviews, audits, incidents, access reviews) | `<3 years>` (one certification cycle) or longer if a contract says so | deleted | ISO 27001 / SOC 2 evidence |
| Customer data received for support (dumps, logs, screenshots, files) | until the ticket closes, at most `<30 days>` | deleted from every place, deletion noted in the ticket | customer's instruction |
| Hosted client stacks (when live) | contract term | on cancel: export to the customer, delete after 30 days (control plane, with confirmation) | contract / DPA |
| Backups of hosted stacks and the client's server | 30 days (`BACKUP_KEEP_DAYS`) | oldest set deleted | recovery |
| Server and access logs | `<12 months>` | deleted | security monitoring |
| Support tickets | `<3 years>` after closing | deleted or anonymised | service record |
| Customer contacts and contracts | contract term + `<8 years>` | deleted | tax and contract law `<check>` |
| Dataviv staff records | per Dataviv's own HRMS retention settings (default: personal data 3 years after leaving, pay 8 years) | anonymised / deleted by the retention job | labour, tax law `<check>` |
| Candidates who were not hired | 12 months | deleted (HRMS retention job) | consent / legitimate interest |

## 2. Customer data in support

- Ask for the least data that shows the problem; prefer anonymised data or a screen share.
- Received data goes only into `<the encrypted support folder>`, never onto a test site, personal storage, chat or
  an AI tool that is not approved for it.
- Record in the ticket: what was received, where it is kept, who opened it, when it was deleted.
- The support lead checks the folder every month and deletes anything past its date.

## 3. Hosted client data

Dataviv processes it only on the customer's instructions (contract / DPA). The customer uses the product's own
retention, legal holds and "my data" export (customer kit `../11_DATA_RETENTION_AND_DELETION.md`). On request
Dataviv helps with data-subject requests within `<10 working days>`.

## 4. Deleting media and equipment

- Laptops and disks are wiped (or destroyed) before reuse, return or disposal, with a record (device, method,
  date, who). MDM remote wipe for lost devices.
- Cloud volumes and snapshots are deleted when a stack is removed; the provider's deletion terms are on file.
- Encrypted data is still wiped; losing the key is not treated as deletion on its own.

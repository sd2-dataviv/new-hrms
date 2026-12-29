# Access control (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Director>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. Systems and who gets what

| System | Roles | Who approves | MFA |
|---|---|---|---|
| Git host (`<GitHub org>`) | owner (2 people), maintainer (can merge after review), developer (push to branches), read | Engineering lead; owners by the director | required for the whole organisation |
| CI and image registry | admin (2), pipeline tokens scoped to one repo / job | Engineering lead | required |
| Cloud / VPS console (`<provider>`) | admin (2), operator, billing | Operations lead | required, hardware key for admins `<if possible>` |
| Servers (the client's server, cloud stacks, control plane) | SSH by named key; `sudo` for operators only | Operations lead | SSH keys with a passphrase; console behind MFA |
| Domain, DNS and proxy (`<registrar>`, `<Cloudflare>`) | admin (2) | Director | required |
| E-mail and office suite | admin (2), users | Director | required |
| Password manager | admin (2), users with shared vaults by team | Security owner | required |
| Android signing / Play Console | owner (2), release manager | Director | required |
| Dataviv's HRMS instance | as the product's roles (HR sub-roles, auditor read-only) | Security owner | two-step required for HR |
| Customer systems (support) | none standing; per ticket only (§4) | the customer | the customer's HRMS two-step |

- No shared accounts. Service accounts and tokens have a named owner and are listed in the password manager.
- At least two people hold owner / admin on every critical system, so one lost account doesn't lock Dataviv out.
- Personal git host accounts may be used only if they are members of the organisation with MFA enforced; access
  ends when the person leaves.

## 2. Joiners, movers, leavers

- **Joiner:** HR records the start date, NDA and background check; the security owner creates accounts from a
  checklist by role; the person signs the policies and starts the course in week one.
- **Mover:** access for the old role is removed in the same week as the new access is given.
- **Leaver:** on the last day: git host, cloud, servers (SSH keys removed from `authorized_keys`), e-mail, DNS,
  password manager, Play Console, Dataviv's HRMS; rotate any shared secret the person knew; collect or wipe the
  laptop (`12_...`). Record it on the offboarding checklist.

## 3. Quarterly access review

- Every quarter the security owner exports the member lists of each system in §1 and the system owner confirms
  each person and token, or removes it. Record: date, system, who reviewed, removals.
- For Dataviv's own HRMS instance use **Access review** in the app (signed result, Excel / PDF).
- Inactive accounts (no use in 90 days) and tokens older than 12 months are removed or rotated.
- Record the review in Registers → Reviews (kind: internal audit or a note) and attach the exports.

## 4. Support access to customer systems

Dataviv has no standing access to any customer deployment.

1. The customer raises a ticket. The support lead decides if access is needed; a screen share where the customer
   drives is preferred.
2. If direct access is needed, the **customer** approves it in writing (ticket or e-mail): who, what system, why,
   for how long.
3. The customer creates a named account for the Dataviv person (in the HRMS, the **Auditor (read only)** HR access
   where it is enough), or opens a time-limited SSH / VPN session. Never a shared admin password.
4. Dataviv logs the session in `<support access log>`: ticket, customer approver, person, start, end, what was done.
   The customer's HRMS also records the account's sign-ins and actions in its audit log.
5. At the end the customer disables the account; Dataviv confirms in the ticket. Any data received is handled under
   `11_DATA_RETENTION_AND_DELETION.md`.
6. Cloud stacks run by Dataviv: operators may reach the server for operations; reading a client's HR data inside
   the HRMS still needs the client's approval as above.

## 5. Passwords and authentication

- A password manager for every work password; unique, at least 14 characters or a generated passphrase.
- MFA everywhere it is offered; an authenticator app or hardware key, not SMS where avoidable.
- SSH: ed25519 keys with a passphrase, one key per person per device; password SSH and root login off on servers.
- Git: sign in with SSO or MFA; push over SSH or a fine-grained token that expires; commit signing `<recommended>`.

## 6. Privileged access

- Admin rights are used only for admin work; day-to-day work uses a normal account.
- `sudo` and database access on servers are logged (shell history plus `<auditd / provider log>`).
- Production secrets (`.env` of the client's server and the cloud stacks, `CP_MASTER_KEY`, the backup keys) are
  readable only by the operations lead and one named deputy.
